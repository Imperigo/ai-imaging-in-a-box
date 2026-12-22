"""A1387 «Achse gezeigt wie gerechnet»: Was die Seite als Hochachse zeigt, damit wird gerechnet.

Befund (Gegenlesung A1198 Runde 2): Steht die Achse durch die Umwandlung fest und ist in den
Einstellungen Z gewählt, stand auf der Seite «Y oben», und gerechnet wurde mit Z. Das Haus liegt
im Bild dann auf der Seite, und nichts auf der Seite sagt, warum.

Gefahren in Chromium ohne Kopf gegen den echten ``server.py`` und die echte Kette, mit der
Werkbank aus A1198: Sie hält fest, mit welcher Achse der Geometrieschritt wirklich rechnet.
"""
from __future__ import annotations

import pytest

from aiimaging import projekt
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)
from test_a1198_hochachse_vorschlag import (  # noqa: F401 (Vorrichtungen)
    ANDERE, SZENEN, _gespeichert, _keine_entwicklerworte, _mappe, werk)
from test_a1291_varianten import FENSTER, _bis_zum_ende, _starte, browser  # noqa: F401
from test_a1338_einstellungen import _uebernimm
from test_hochachse import FASSADE_OHNE_GELAENDE


def _umgewandelt(ort, *, liegt: str = "Y", **einstellungen):
    """Eine Mappe, deren Achse die Umwandlung festgelegt hat: So steht sie nach einer IFC da."""
    mappe = _mappe(ort, SZENEN[liegt], **einstellungen)
    p = _gespeichert(mappe)
    p["import"].update(hochachse="Y", hochachse_steht_fest=True)
    projekt.speichere(p, mappe)
    return mappe


#: Was ein Mensch zur Hochachse liest: die Zeile am Modell, der Satz darunter, die Auswahl.
_LESE = """(() => {
  document.querySelectorAll('.felder').forEach((f) => { f.hidden = false; });
  const w = document.querySelector('[data-name="up_axis"]');
  const b = document.getElementById('oben');
  return {zeile: /Hochachse\\s+([^\\n]*)/.exec(document.getElementById('modell').innerText)[1],
          auswahl: w.selectedOptions[0].textContent, wert: w.value,
          satz: b ? b.innerText : '', auffaellig: !!b && b.className === 'meldung',
          knoepfe: b ? [...b.querySelectorAll('button')].map((k) => k.textContent) : [],
          riss: !document.getElementById('rissblock').hidden,
          quer: document.documentElement.scrollWidth - window.innerWidth,
          ueberstand: !!b && b.scrollWidth > b.clientWidth + 1};
})()"""


def _waehle(tab, wert: str) -> None:
    tab.werte("""(() => {
      document.querySelectorAll('.felder').forEach((f) => { f.hidden = false; });
      const w = document.querySelector('[data-name="up_axis"]');
      w.value = %r; w.dispatchEvent(new Event('input', {bubbles: true}));
    })()""" % wert)


def _rechne(tab, adresse, werk) -> str:
    """Rechnen und sagen, mit welcher Achse der Geometrieschritt lief."""
    werk.achsen.clear()
    _starte(tab, 1)
    _bis_zum_ende(tab, adresse)
    assert len(werk.achsen) == 1, werk.achsen
    return werk.achsen[0]


# ---------------------------------------------------------------------- Satz 1: jede Lage

@pytest.mark.parametrize("fest, gesetzt, gilt", [
    (True, None, "Y"), (True, "Y", "Y"), (True, "Z", "Z"), (True, "z-up", "Z"),
    (False, "Y", "Y"), (False, "Z", "Z")])
def test_zeile_auswahl_und_lauf_nennen_dieselbe_achse(
        browser, server_modul, werk, tmp_path, fest, gesetzt, gilt):
    angabe = {} if gesetzt is None else {"up_axis": gesetzt}
    mappe = (_umgewandelt if fest else lambda o, **e: _mappe(o, SZENEN["Y"], **e))(tmp_path, **angabe)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        g = tab.werte(_LESE)
        assert g["zeile"].startswith(f"{gilt} oben"), g
        assert g["auswahl"].startswith(f"{gilt} oben"), g
        assert _rechne(tab, adresse, werk) == gilt


# ------------------------------------------------------------ Satz 2: die Wahl gilt sichtbar

@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
def test_wer_gegen_die_umwandlung_waehlt_liest_es_und_kommt_mit_einem_klick_zurueck(
        browser, server_modul, werk, tmp_path, fenster):
    mappe = _umgewandelt(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        g = tab.werte(_LESE)
        assert g["zeile"] == "Y oben" and g["auswahl"] == "Y oben, aus der Umwandlung", g
        assert not g["satz"], "ohne Abweichung gibt es nichts zu fragen"

        _waehle(tab, "Z")
        _uebernimm(tab)
        g = tab.werte(_LESE)
        assert g["zeile"] == "Z oben (angegeben)" and g["auswahl"] == "Z oben", g
        assert "Gerechnet wird mit Z oben" in g["satz"] and "mit Y oben gespeichert" in g["satz"], g
        assert g["auffaellig"], "die Warnung steht nicht im Grau der Nebensätze"
        assert "auf der Seite" in g["satz"] and g["knoepfe"] == ["Zu Y oben wechseln"], g
        assert g["quer"] <= 0 and not g["ueberstand"], g
        _keine_entwicklerworte(tab)
        assert _rechne(tab, adresse, werk) == "Z"

        # Nach einem Lauf steht die Seite je nach Ladezeit unten bei den Bildern.
        tab.werte("document.getElementById('oben').scrollIntoView({block: 'center'})")
        tab.klicke('#oben button[data-achse="Y"]')
        tab.warte_auf("!document.getElementById('oben')")
        g = tab.werte(_LESE)
        assert g["zeile"] == "Y oben" and g["auswahl"].startswith("Y oben"), g
        assert _rechne(tab, adresse, werk) == "Y"
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == "Y"


def test_eine_getippte_wahl_gilt_beim_rechnen_und_steht_danach_da(
        browser, server_modul, werk, tmp_path):
    """Ohne «übernehmen»: Seit A1353 gilt beim Rechnen, was in den Feldern steht."""
    with _Flaeche(server_modul, _umgewandelt(tmp_path)) as adresse, _Offen(browser, adresse) as tab:
        _waehle(tab, "Z")
        assert _rechne(tab, adresse, werk) == "Z"
        g = tab.werte(_LESE)
        assert g["zeile"] == "Z oben (angegeben)" and "Gerechnet wird mit Z oben" in g["satz"], g


def test_zurueck_auf_die_umwandlung_nimmt_die_angabe_aus_der_mappe(
        browser, server_modul, tmp_path):
    mappe = _umgewandelt(tmp_path, up_axis="Z")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        _waehle(tab, "")
        _uebernimm(tab)
        assert tab.werte(_LESE)["zeile"] == "Y oben"
    assert "up_axis" not in _gespeichert(mappe)["einstellungen"]


# ---------------------------------------------------------- Satz 3: eine bestehende Mappe

@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
def test_eine_mappe_mit_alter_angabe_zeigt_beim_oeffnen_womit_gerechnet_wird(
        browser, server_modul, tmp_path, fenster):
    """Der Weg dahin: Erst kam ein Modell mit Z oben, dann eine neue Fassung als IFC."""
    mappe = _umgewandelt(tmp_path, up_axis="Z")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        g = tab.werte(_LESE)
        assert g["zeile"] == "Z oben (angegeben)" and g["wert"] == "Z", g
        assert "Gerechnet wird mit Z oben" in g["satz"] and g["knoepfe"], g
        assert g["quer"] <= 0 and not g["ueberstand"], g
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == "Z", "Öffnen ändert nichts"


def test_spricht_die_messung_fuer_die_angabe_warnt_der_satz_nicht(server_modul, tmp_path):
    """Ein Export, der seine Achse falsch nennt: Dann ist Z richtig, und der Weg bleibt offen."""
    daten = server_modul.sicht(_umgewandelt(tmp_path, liegt="Z", up_axis="Z"))
    assert "spricht für deine Angabe" in daten["oben"]["satz"]
    assert not daten["oben"]["warnung"]
    assert "auf der Seite" not in daten["oben"]["satz"]
    assert [k["achse"] for k in daten["oben"]["knoepfe"]] == ["Y"]


def test_eine_unlesbare_angabe_heisst_nicht_y_oben(browser, server_modul, tmp_path):
    """Mit ihr rechnet die Kette nicht; dann steht auch keine Achse da, sondern die Frage."""
    mappe = _umgewandelt(tmp_path, up_axis="Zeichnung")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        g = tab.werte(_LESE)
        assert g["zeile"] == "noch nicht gewählt" and g["auswahl"] == "nicht angegeben", g
        assert ANDERE["Z"] in g["knoepfe"][0] and len(g["knoepfe"]) == 2, g


# ------------------------------------------------- Runde 2: ein Haus ohne Gelände, grosse Wand

@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
def test_ohne_gelaende_bestaetigt_eine_grosse_wand_die_angabe_nicht_ohne_vorbehalt(
        browser, server_modul, tmp_path, fenster):
    """Hier ist Z falsch. Der Satz darf den Architekten nicht in der Angabe bestärken, ohne zu
    sagen, wann die Messung täuscht und was dann zu tun ist."""
    mappe = _mappe(tmp_path, FASSADE_OHNE_GELAENDE, up_axis="Z")
    p = _gespeichert(mappe)
    p["import"].update(hochachse="Y", hochachse_steht_fest=True)
    projekt.speichere(p, mappe)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        g = tab.werte(_LESE)
        assert "spricht für deine Angabe" in g["satz"], "Vorlage: die Wand täuscht die Messung"
        assert "Hat das Modell kein Gelände, kann eine grosse Wand die Messung täuschen" in g["satz"]
        assert "nicht aufrecht, wechsle zu Y oben." in g["satz"], g
        assert g["knoepfe"] == ["Zu Y oben wechseln"], g
        assert g["quer"] <= 0 and not g["ueberstand"], g
        _keine_entwicklerworte(tab)
