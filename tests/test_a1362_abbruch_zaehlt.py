"""A1362 «Abbruch zählt den Fehlschlag»: Eine angehaltene Reihe trennt gescheitert von nicht begonnen.

Befunde 1 bis 3 der Gegenlesung G-A1291. Scheiterte genau die Variante, während der abgebrochen wurde, fehlte
sie in der Zählung, und ihr Grund stand hinter den nicht begonnenen. Dieselbe Mappe über eine Verknüpfung hiess
«andere Mappe». Und eine angehaltene Reihe meldete dem iPad «fehler».

Gefahren wie A1291: Chromium ohne Kopf gegen den echten ``server.py`` und die echte Kette, nur die Rechenschritte
sind Attrappen.
"""
from __future__ import annotations

import json
import re
import time

import pytest
import test_a1291_varianten as r
import test_flaeche_fuer_die_app as app
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)

from aiimaging import kette

browser = r.browser
GRUND, PRUEFGRUND = r.GRUND, "Die Prüfung fand keine Umrisse."
SATZ = "document.getElementById('laufsatz').textContent"


class _Werk(r._Werk):
    """Scheitert und hält an, wo es die Probe sagt: ``(Schritt, Startwert)``."""

    def __init__(self, scheitert=(), halt=None):
        super().__init__({})
        self.scheitert, self.halt, self.startwert = set(scheitert), halt, r.ERSTE

    def _hier(self, schritt):
        if (schritt, self.startwert) == self.halt:
            self.erreicht.set()
            assert self.weiter.wait(60), "die Probe hat den Lauf nie weitergeschickt"
        return (schritt, self.startwert) in self.scheitert

    def multipass(self, **k):
        self._hier("multipass")
        return super().multipass(**k)

    def render(self, *, knoten, **k):
        self.startwert = knoten.params["seed"]
        if self._hier("render"):
            return {"status": "fehler", "error": GRUND}
        return super().render(knoten=knoten, **k)

    def qa(self, **k):
        if self._hier("qa"):
            return {"status": "fehler", "error": PRUEFGRUND}
        return super().qa(**k)


@pytest.fixture
def werk(monkeypatch):
    offen = []

    def setze(scheitert=(), halt=None):
        w = _Werk(scheitert, halt)
        for art, schritt in w.tabelle().items():
            monkeypatch.setitem(kette.AUSFUEHRER, art, schritt)
        monkeypatch.setattr(kette, "render_ausfuehrer", lambda **_k: w.render)
        offen.append(w)
        return w

    yield setze
    for w in offen:
        w.weiter.set()


def _halte_an(tab, adresse, w) -> None:
    assert w.erreicht.wait(30)
    tab.warte_auf("!document.getElementById('abbrechen').hidden && !!gesehenerLauf")
    tab.werte("document.getElementById('abbrechen').scrollIntoView({block: 'center'})")
    tab.klicke("#abbrechen")
    ende = time.monotonic() + 15
    while not r._api(adresse)["abbruch_verlangt"]:
        assert time.monotonic() < ende, "der Abbruch kam nie an"
        time.sleep(0.05)
    w.weiter.set()


def _zahlen(satz: str) -> dict:
    """Die Zahlen des Satzes, vor dem Grund."""
    kopf = satz.split(" — ", 2)[1] if satz.startswith("Angehalten") else satz.split(" — ")[0]
    aus = {"mit_bild": 0}
    for zahl, was in re.findall(r"(\d+) (?:Bild(?:er)?|Varianten?) (eingetragen|fehlgeschlagen|nicht begonnen|"
                                r"nicht fertig gerechnet)", kopf):
        aus[was] = int(zahl)
    if "(mit Bild)" in kopf:
        aus["mit_bild"] = aus["fehlgeschlagen"]
    elif m := re.search(r"\((\d+) davon mit Bild\)", kopf):
        aus["mit_bild"] = int(m[1])
    return aus


def _summe(z: dict) -> int:
    return sum(v for k, v in z.items() if k != "mit_bild") - z["mit_bild"]


E, M, L = r.ERSTE, r.MITTLERE, r.LETZTE
#: Name: (was scheitert, wo angehalten wird, der ganze Satz)
FAELLE = {
    "selbst": ({("render", M)}, ("render", M),
               f"Angehalten — 1 Bild eingetragen, 1 Variante nicht begonnen, 1 Variante fehlgeschlagen — render: {GRUND}"),
    "die-erste": ({("render", E)}, ("render", E),
                  f"Angehalten — 0 Bilder eingetragen, 2 Varianten nicht begonnen, 1 Variante fehlgeschlagen — render: {GRUND}"),
    "die-letzte": ({("render", L)}, ("render", L),
                   f"Angehalten — 2 Bilder eingetragen, 1 Variante fehlgeschlagen — render: {GRUND}"),
    "frueher-und-selbst": ({("render", E), ("render", M)}, ("render", M),
                           f"Angehalten — 0 Bilder eingetragen, 1 Variante nicht begonnen, 2 Varianten fehlgeschlagen — render: {GRUND}"),
    "frueher": ({("render", E)}, ("qa", M),
                f"Angehalten — 1 Bild eingetragen, 1 Variante nicht begonnen, 1 Variante fehlgeschlagen — render: {GRUND}"),
    "in-der-pruefung": ({("qa", M)}, ("qa", M),
                        f"Angehalten — 2 Bilder eingetragen, 1 Variante nicht begonnen, 1 Variante fehlgeschlagen (mit Bild) — qa: {PRUEFGRUND}"),
    "beides": ({("render", E), ("qa", M)}, ("qa", M),
               "Angehalten — 1 Bild eingetragen, 1 Variante nicht begonnen, 2 Varianten fehlgeschlagen (1 davon mit Bild)"
               f" — render: {GRUND}; qa: {PRUEFGRUND}"),
    "vor-dem-bild": (set(), ("multipass", E),
                     "Angehalten — 0 Bilder eingetragen, 1 Variante nicht fertig gerechnet, 2 Varianten nicht begonnen"),
    "ohne-fehlschlag": (set(), ("render", M), "Angehalten — 2 Bilder eingetragen, 1 Variante nicht begonnen"),
}


# ------------------------------------------------------------------------- Sätze 1 und 3
@pytest.mark.parametrize("fall", FAELLE)
def test_angehalten_trennt_gescheitert_von_nicht_begonnen(browser, server_modul, werk, tmp_path, fall):
    scheitert, halt, satz = FAELLE[fall]
    w, mappe = werk(scheitert, halt), r._mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        r._starte(tab)
        _halte_an(tab, adresse, w)
        g, e = r._bis_zum_ende(tab, adresse), r._api(adresse)["ergebnis"]
    assert g["satz"] == satz, g
    assert g["zeichen"] == "angehalten" and "nicht-gemessen" in g["klassen"] and g["gruen"] == 0, g
    assert _summe(_zahlen(g["satz"])) == 3, "die Zahlen ergeben die ganze Reihe"
    assert len(r._bilder(mappe)) == g["karten"] == _zahlen(g["satz"])["eingetragen"], g
    assert g["quer"] <= 0 and not g["ueberstand"], g
    # Satz 3: Das iPad schreibt «Letzter Lauf: » und dahinter genau dieses Feld.
    assert e["status"] == "angehalten" and e["abgebrochen"] is True, e


def test_auch_ohne_abbruch_ergeben_die_zahlen_die_reihe(browser, server_modul, werk, tmp_path):
    """Scheitert nur die Prüfung, ist das Bild da und die Variante gescheitert: Sie zählt sonst zweimal."""
    werk({("qa", M)})
    g = r._fahre(browser, server_modul, r._mappe(tmp_path))
    assert g["satz"] == f"3 Bilder eingetragen, 1 Variante fehlgeschlagen (mit Bild) — qa: {PRUEFGRUND}", g
    assert _summe(_zahlen(g["satz"])) == 3 and g["zeichen"] == "fehlgeschlagen", g
    assert g["api"]["ergebnis"]["status"] == "fehler"


def test_ein_einzelner_angehaltener_lauf_spricht_nicht_von_varianten(browser, server_modul, werk, tmp_path):
    w = werk({("render", E)}, ("render", E))
    with _Flaeche(server_modul, r._mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        r._starte(tab, 1)
        _halte_an(tab, adresse, w)
        g, e = r._bis_zum_ende(tab, adresse), r._api(adresse)["ergebnis"]
    assert g["satz"] == f"Angehalten — 0 Bilder eingetragen — render: {GRUND}", g
    assert e["status"] == "angehalten" and e["varianten_gescheitert"] is None, e


def test_ein_abbruch_nach_dem_letzten_schritt_heisst_nicht_angehalten(browser, server_modul, werk, tmp_path):
    """Verlangt ist nicht gewirkt: Scheitert die letzte Prüfung, ist die Reihe ganz gelaufen und gescheitert."""
    w = werk({("qa", L)}, ("qa", L))
    with _Flaeche(server_modul, r._mappe(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        r._starte(tab)
        _halte_an(tab, adresse, w)
        g, e = r._bis_zum_ende(tab, adresse), r._api(adresse)["ergebnis"]
    assert g["zeichen"] == "fehlgeschlagen" and e["status"] == "fehler" and e["abgebrochen"] is False, (g, e)


# --------------------------------------------------------------------------------- Satz 2
def _verknuepft(tmp_path):
    a = r._mappe(tmp_path)
    (tmp_path / "Schreibtisch").mkdir()
    link = tmp_path / "Schreibtisch" / "Haus kurz"
    link.symlink_to(a, target_is_directory=True)
    return a, link


@pytest.mark.parametrize("richtung", ["lauf-direkt", "lauf-verknuepft"])
def test_dieselbe_mappe_ueber_eine_verknuepfung_ist_keine_andere(browser, server_modul, werk, tmp_path, richtung):
    werk({("render", E)})
    a, link = _verknuepft(tmp_path)
    lauf, offen = (a, link) if richtung == "lauf-direkt" else (link, a)
    with _Flaeche(server_modul, lauf) as adresse, _Offen(browser, adresse) as tab:
        r._starte(tab)
        r._bis_zum_ende(tab, adresse)
        r._oeffne(tab, offen)
        g = tab.werte(r._LESE)
        assert g["satz"].startswith("2 Bilder eingetragen, 1 Variante fehlgeschlagen"), g
        # Ein anderes Geraet startet unter der anderen Schreibweise, waehrend diese offen ist.
        tab.werte("fetch('/api/rechne', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: "
                  f"JSON.stringify({{ordner: {json.dumps(str(lauf))}, varianten: 3}})}}).then(fortschrittHolen)")
        g = r._bis_zum_ende(tab, adresse)
        assert "anderen Mappe" not in g["satz"] + g["stand"], g


def test_getipptes_bleibt_wenn_dieselbe_mappe_anders_geoeffnet_wird(browser, server_modul, werk, tmp_path):
    werk()
    a, link = _verknuepft(tmp_path)
    with _Flaeche(server_modul, a) as adresse, _Offen(browser, adresse) as tab:
        r._oeffne(tab, a)
        tab.werte("""(() => { const e = document.querySelector('[data-name="prompt"]'); e.value = 'Morgennebel';
                     e.dispatchEvent(new Event('input', {bubbles: true})); })()""")
        r._oeffne(tab, link)
        assert tab.werte("""document.querySelector('[data-name="prompt"]').value""") == "Morgennebel"


def test_eine_verknuepfung_auf_eine_andere_mappe_bleibt_eine_andere(browser, server_modul, werk, tmp_path):
    """Gleicher Name, anderer Ort: Verglichen wird der Ort."""
    werk({("render", E)})
    a, b = r._mappe(tmp_path / "eins"), r._mappe(tmp_path / "zwei")
    (tmp_path / "drei").mkdir()
    link = tmp_path / "drei" / "Haus A"
    link.symlink_to(b, target_is_directory=True)
    with _Flaeche(server_modul, a) as adresse, _Offen(browser, adresse) as tab:
        r._starte(tab)
        r._bis_zum_ende(tab, adresse)
        r._oeffne(tab, link)
        assert tab.werte(SATZ).startswith("In der anderen Mappe «Haus A»: 2 Bilder"), tab.werte(SATZ)


def test_die_kennung_der_mappe_ist_kein_plattenpfad(server_modul, tmp_path):
    a, link = _verknuepft(tmp_path)
    kennung = server_modul.sicht(link)["mappe_kennung"]
    assert kennung == server_modul.sicht(a)["mappe_kennung"] and re.fullmatch(r"[0-9a-f]{16}", kennung)
    stand = server_modul.Laufstand()
    assert stand.sicht()["mappe_kennung"] is None
    stand.beginne(link)
    assert stand.sicht()["mappe_kennung"] == kennung and stand.sicht()["ordner"] == str(link)


# ----------------------------------------------------------------------------- Skizzenreihe
def test_eine_skizzenreihe_zaehlt_gleich(server_modul, tmp_path, monkeypatch):
    """Zwei Skizzen, bei der ersten wird abgebrochen und sie scheitert. Die Skizze selbst ist kein Bild der Reihe."""
    monkeypatch.setattr(server_modul, "LAUFSTAND", server_modul.Laufstand())
    mappe = r._mappe(tmp_path)

    class _Voll(app._Modell):
        def __call__(self, parameter):
            server_modul.LAUFSTAND.verlange_abbruch()
            raise RuntimeError(GRUND)

    app._haenge_ein(monkeypatch, app._Werkbank(), _Voll())
    a, b = (app._skizze_schicken(server_modul, mappe, bemerkung=was).daten["skizze"] for was in ("Vordach", "Erker"))
    start = app._post(server_modul, server_modul.WEG_RECHNE_SKIZZE, {"ordner": str(mappe), "skizze": [a, b]})
    assert start.codes == [200], start.text
    e = app._warte(server_modul)["ergebnis"]
    assert (e["status"], e["vermerkt"], e["varianten_gescheitert"], e["varianten_gescheitert_mit_bild"],
            e["varianten_nicht_fertig"], e["varianten_nicht_begonnen"]) == ("angehalten", 0, 1, 0, 0, 1), e
