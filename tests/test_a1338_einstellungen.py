"""A1338 «Einstellungen bleiben stehen»: Zwei Fenster überschreiben sich nicht die Einstellungen.

Fund F1 der Suche als frischer Nutzer: Die Seite schickte beim Übernehmen alle Felder, leere als
``null``. Ein Fenster, das länger offen war, löschte damit still Prompt und Standpunkt, die in
einem anderen gesetzt worden waren.

Gefahren in Chromium ohne Kopf gegen den echten ``server.py``, zwei Fenster auf einer Mappe.
Synthetische Geometrie (Regel 3), DevTools-Teil aus A0851, keine neue Abhängigkeit (E8).
"""
from __future__ import annotations

import inspect
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, kette, projekt
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe
from test_a1285_bericht_knopf import _chromium

FENSTER = ((1024, 640), (1440, 900))
AUGE, BLICK = [40.0, -30.0, 1.6], [10.0, 5.0, 4.5]


@pytest.fixture(scope="module")
def browser():
    with _chromium() as b:
        yield b


@pytest.fixture
def mappe(tmp_path):
    quelle = _schreibe(tmp_path / "haus.glb", SZENE_Y_OBEN)
    arbeitsgang.lege_an(tmp_path / "Haus A", quelle, einstellungen={
        "prompt": "Abendlicht", "seed": 7, "up_axis": "Y"})
    return tmp_path / "Haus A"


def _steht(mappe) -> dict:
    return projekt.oeffne(mappe)["projekt"]["einstellungen"]


def _post(adresse: str, rumpf: dict) -> tuple[int, dict]:
    anfrage = urllib.request.Request(
        adresse + "api/einstellungen", data=json.dumps(rumpf).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(anfrage, timeout=30) as a:
            return a.status, json.loads(a.read())
    except urllib.error.HTTPError as fehler:
        return fehler.code, json.loads(fehler.read())


def _feld(name: str) -> str:
    return f"document.querySelector('.felder [data-name=\"{name}\"]')"


def _tippe(tab, name: str, text: str) -> None:
    tab.werte(f"(() => {{ const e = {_feld(name)}; e.closest('.felder').hidden = false;"
              f" e.value = {json.dumps(text)}; e.dispatchEvent(new Event('input')); }})()")


def _uebernimm(tab) -> str:
    """Der echte Klick auf «Einstellungen übernehmen»; gibt den Satz im Kopf zurück."""
    tab.werte("""(() => { const k = [...document.querySelectorAll('#baum button')]
        .find((b) => b.textContent === 'Einstellungen übernehmen'); k.id = 'probeknopf';
        k.scrollIntoView({block: 'center'}); })()""")
    tab.werte("document.getElementById('stand').textContent = 'übernimmt …'")
    tab.klicke("#probeknopf")
    tab.warte_auf("!/^(übernimmt|lädt)/.test(document.getElementById('stand').textContent)"
                  " && !/Bild/.test(document.getElementById('stand').textContent)")
    return tab.werte("document.getElementById('stand').textContent")


def _standpunkt(tab, x: float, y: float) -> str:
    """Zwei echte Klicks in den Grundriss und «Standpunkt übernehmen»."""
    tab.werte("document.getElementById('riss').scrollIntoView({block: 'center'})")
    for fx, fy in ((x, y), (0.5, 0.5)):
        r = tab.werte("(() => { const r = document.getElementById('riss').getBoundingClientRect();"
                      " return [r.left, r.top, r.width, r.height]; })()")
        for art in ("mouseMoved", "mousePressed", "mouseReleased"):
            tab.rufe("Input.dispatchMouseEvent", type=art, x=r[0] + fx * r[2], y=r[1] + fy * r[3],
                     button="left", clickCount=0 if art == "mouseMoved" else 1)
    return _druecke_standpunkt(tab)


def _druecke_standpunkt(tab) -> str:
    tab.warte_auf("!document.getElementById('rissuebernehmen').disabled")
    tab.werte("document.getElementById('rissuebernehmen').scrollIntoView({block: 'center'})")
    tab.klicke("#rissuebernehmen")
    tab.warte_auf("!['', 'Übernimmt …'].includes("
                  "document.getElementById('rissstatus').textContent)")
    return tab.werte("document.getElementById('rissstatus').textContent")


# ---------------------------------------------------------------------------- Satz 1

@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_das_aeltere_fenster_laesst_prompt_und_standpunkt_stehen(
        browser, server_modul, mappe, groesse):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *groesse) as b, \
            _Offen(browser, adresse, *groesse) as a:
        _tippe(a, "prompt", "Morgennebel")
        _uebernimm(a)
        assert _standpunkt(a, 0.2, 0.8).startswith("Standpunkt übernommen")
        nach_a = _steht(mappe)
        assert nach_a["prompt"] == "Morgennebel" and nach_a["auge"] and nach_a["blick_auf"]

        _tippe(b, "seed", "11")
        satz = _uebernimm(b)

        jetzt = _steht(mappe)
        assert {k: jetzt.get(k) for k in ("prompt", "auge", "blick_auf")} == {
            k: nach_a[k] for k in ("prompt", "auge", "blick_auf")}
        assert jetzt["seed"] == 11 and satz == "Einstellungen übernommen."
        assert b.werte(_feld("prompt") + ".value") == "Morgennebel", "B zeigt den neuen Stand"


def test_dasselbe_feld_wird_gemeldet_und_die_eingabe_bleibt_stehen(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b, \
            _Offen(browser, adresse) as a:
        _tippe(a, "prompt", "Morgennebel")
        _uebernimm(a)
        _tippe(b, "prompt", "Schneetreiben")
        _tippe(b, "seed", "11")
        satz = _uebernimm(b)

        assert _steht(mappe)["prompt"] == "Morgennebel" and _steht(mappe)["seed"] == 7
        assert "der Prompt (jetzt «Morgennebel»)" in satz and "noch nicht übernommen" in satz
        assert "«Einstellungen übernehmen»" in satz
        assert b.werte(_feld("prompt") + ".value") == "Schneetreiben"
        assert b.werte(_feld("seed") + ".value") == "11"
        # Der Satz steht auch beim Knopf, im Fenster zu sehen.
        assert b.werte("document.getElementById('uebernahmestand').textContent") == satz

        assert _uebernimm(b) == "Einstellungen übernommen.", "das zweite Mal ist es gewollt"
        assert _steht(mappe)["prompt"] == "Schneetreiben" and _steht(mappe)["seed"] == 11


def test_der_standpunkt_aus_zwei_fenstern_wird_nicht_ersetzt(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b, \
            _Offen(browser, adresse) as a:
        _standpunkt(a, 0.2, 0.8)
        von_a = _steht(mappe)["auge"]
        satz = _standpunkt(b, 0.8, 0.8)
        assert _steht(mappe)["auge"] == von_a
        assert "der Standpunkt" in satz and "«Standpunkt übernehmen»" in satz
        assert "auge" not in satz and "blick_auf" not in satz
        assert _druecke_standpunkt(b).startswith("Standpunkt übernommen"), "die Punkte sind weg"
        assert _steht(mappe)["auge"] != von_a


def test_ohne_aenderung_wird_nichts_geschrieben(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b:
        vorher = projekt.oeffne(mappe)["projekt"]["stand_nr"]
        assert "nichts geändert" in _uebernimm(b)
        assert projekt.oeffne(mappe)["projekt"]["stand_nr"] == vorher


# ---------------------------------------------------------------------------- Satz 2

def test_ein_feld_bewusst_leeren_geht_weiter(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b:
        _tippe(b, "seed", "")
        assert _uebernimm(b) == "Einstellungen übernommen."
        assert "seed" not in _steht(mappe) and _steht(mappe)["prompt"] == "Abendlicht"


# ---------------------------------------------------------------------------- Satz 3

def test_der_server_weist_eine_seite_von_vorher_ab(server_modul, mappe):
    """Sie schickt alle Felder und kein ``gesehen``: genau die Anfrage aus F1."""
    namen = [n for n in inspect.signature(kette.baue_kette).parameters
             if server_modul._angeboten(n, {})]
    alle = {n: None for n in namen} | {"prompt": "Abendlicht", "seed": 11, "up_axis": "Y"}
    p = projekt.oeffne(mappe)["projekt"]
    p["einstellungen"].update(prompt="Morgennebel", auge=AUGE, blick_auf=BLICK)
    projekt.speichere(p, mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        code, antwort = _post(adresse, {"ordner": str(mappe), "einstellungen": alle})
    assert code == 409 and "lade die Seite neu" in antwort["fehler"]
    assert _steht(mappe)["prompt"] == "Morgennebel" and _steht(mappe)["auge"] == AUGE


def test_wer_nur_nennt_was_er_setzt_braucht_nichts_weiter(server_modul, mappe):
    """Das iPad schickt einzelne Felder ohne ``gesehen``: wie bisher."""
    with _Flaeche(server_modul, mappe) as adresse:
        code, _ = _post(adresse, {"ordner": str(mappe), "einstellungen": {"seed": 9}})
    assert code == 200 and _steht(mappe) == {"prompt": "Abendlicht", "seed": 9, "up_axis": "Y"}


@pytest.mark.parametrize("gesehen,werte,code", [
    ({"seed": 7}, {"seed": 9}, 200),
    ({"seed": 8}, {"seed": 9}, 409),
    ({"seed": None}, {"seed": 9}, 409),
    ({"seed": 8}, {"seed": 7}, 200),                            # steht schon so da
    ({"schritte": None}, {"schritte": 20}, 200),
    ({"seed": 8}, {"schritte": 20}, 200),                       # ein fremdes Feld stört nicht
    ({"auge": None, "blick_auf": BLICK}, {"auge": AUGE}, 409),  # nie ein Standpunkt aus zweien
    ("seed", {"seed": 9}, 400),
])
def test_die_regel_je_feld(server_modul, mappe, gesehen, werte, code):
    vorher = _steht(mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        echt, antwort = _post(adresse, {"ordner": str(mappe), "einstellungen": werte,
                                        "gesehen": gesehen})
    assert echt == code, antwort
    assert _steht(mappe) == (vorher | werte if code == 200 else vorher)


def test_es_gibt_nur_einen_weg_der_einstellungen_einer_bestehenden_mappe_schreibt():
    """Knotenansicht, Lot und Mac-App ändern die Einstellungen einer Mappe nicht: Sie legen eine
    neue an oder geben sie nur dem einen Lauf mit. Kommt ein Weg dazu, braucht er diese Regel."""
    wurzel = Path(__file__).resolve().parents[1]
    stellen = [(d.name, z.strip()) for ort in ("src", "oberflaeche")
               for d in sorted((wurzel / ort).rglob("*.py")) if "_beilage" not in d.parts   # Kopie der Fläche (A1380)
               for z in d.read_text(encoding="utf-8").splitlines()
               if '["einstellungen"] =' in z and z.strip().startswith(("p[", "projekt[", "frisch["))]
    assert stellen == [("server.py", 'p["einstellungen"] = gemischt')]
