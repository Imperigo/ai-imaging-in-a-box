"""A1593 «Grob geprüft heisst grob»: «bestanden» verspricht nicht mehr, als die Prüfung weiss.

**Der Befund (Gegenlesung A1591, 23.12.2026):** 3 von 7 absichtlich vertauschten Projekten bestanden
die Prüfung. Auf dem Bild stand «GEPRÜFT», und das PDF nannte dasselbe Bild «nicht gemessen», das auf
der Seite «nicht beurteilbar» hiess. Hier ändern sich nur Wörter.

Gefahren gegen den echten ``server.py``, die Seite in Chromium ohne Kopf (A0851). Alle Bilder sind
synthetisch. Ohne Chromium überspringen nur die Fälle der Seite.
"""

import pytest

from aiimaging import bericht_pdf, kette, projekt
from test_a0851_klick_zum_bild import (  # noqa: F401
    _Flaeche, _mappe_mit, browser, server_modul)
from test_a1361_ohne_bild import (  # noqa: F401
    FERTIG, KARTE, REIHE, _abdruck, _bericht, _hole, _namen, _strom_nach_laenge, tab)

SATZ = "Die Prüfung ist grob. Vergleiche das Bild selbst mit deinem Modell."
SKIZZE = "Nicht anwendbar: Das Bild entstand aus einer Skizze."
#: Wort auf Seite und PDF, Wort auf dem Bild, Urteil und Angabe der Prüfung am Eintrag, Grund.
FAELLE = {
    "bestanden": ("Grobprüfung bestanden", "GROB GEPRÜFT", True, True, "Score 0.91."),
    "durchgefallen": ("durchgefallen", "DURCHGEFALLEN", False, True, "Score 0.31."),
    "nicht beurteilbar": ("nicht beurteilbar", "NICHT BEURTEILBAR", None, False, kette.SATZ_NUR_MIT_TRENNHILFE),
    "nicht gemessen": ("nicht gemessen", "NICHT GEPRÜFT", None, None, "Nicht gemessen: Es fehlt der Tiefenpass."),
    "nicht anwendbar": ("nicht gemessen", "NICHT GEPRÜFT", None, None, SKIZZE),
}


@pytest.fixture(params=FAELLE)
def fall(request, tmp_path):
    """Eine Mappe aus drei Bildern; das mittlere trägt den Fall, die anderen sind durchgefallen."""
    wurzel = _mappe_mit(tmp_path, 3)
    p = projekt.oeffne(wurzel)["projekt"]
    wort, auf_dem_bild, urteil, anwendbar, grund = FAELLE[request.param]
    for i, b in enumerate(p["bilder"]):
        u, a, g = (urteil, anwendbar, grund) if i == 1 else (False, True, "Score 0.31.")
        b.update(geometrie_bestanden=u, geometrie_gemessen=u is not None,
                 score=None if u is None else 0.91 if u else 0.31, schwelle=None if u is None else 0.65)
        b["herkunft"].update(grund=g, messung={"gesamtwert_anwendbar": a})
    projekt.speichere(p, wurzel)
    return wurzel, wort, auf_dem_bild, grund


def _flach(text):
    return " ".join(text.split())


def test_seite_und_pdf_nennen_dasselbe_urteil(server_modul, fall, tab):  # noqa: F811
    mappe, wort, auf_dem_bild, grund = fall
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        karte, reihe = tab.werte(KARTE % 1), tab.werte(REIHE % 1)
        zeichen = tab.werte("document.querySelectorAll('#bilder > .bild')[1].querySelector('.kopf .zeichen').innerText")
    assert zeichen.split(" · ")[0] == wort
    seite = _flach(_bericht(mappe)[2])
    assert f"Urteil: {wort} Begründung: {grund}" in seite
    for text in (karte, reihe):
        assert auf_dem_bild in text and (grund in text or wort.endswith(("bestanden", "gefallen"))), text
        # Der Satz steht am bestandenen Bild einmal, an jedem anderen nie.
        assert text.count(SATZ) == (wort == "Grobprüfung bestanden"), text
        assert "Die Geometrieprüfung ist bestanden" not in text


def test_das_pdf_sagt_den_satz_einmal_auf_dem_deckblatt(fall):
    deckblatt, *bilder = map(_flach, _bericht(fall[0]))
    assert deckblatt.count(SATZ) == 1 and not any(SATZ in b for b in bilder)
    gut = fall[1] == "Grobprüfung bestanden"
    schlecht = 2 + (fall[1] == "durchgefallen")
    assert (f"3 Bilder. Grobprüfung: {int(gut)} bestanden, {schlecht} durchgefallen, "
            f"{3 - gut - schlecht} ohne Urteil.") in deckblatt


def test_ohne_bilddatei_steht_auch_im_pdf_kein_nicht_beurteilbar(fall):
    mappe, wort, _, _ = fall
    (mappe / _namen(mappe)[1]).unlink()
    seite = _flach(_bericht(mappe)[2])
    assert ("Urteil: Bild fehlt" in seite) is (wort != "nicht gemessen") and "beurteilbar" not in seite


def test_der_server_aendert_nur_woerter(server_modul, fall):  # noqa: F811
    mappe, wort, _, grund = fall
    stand = _abdruck(mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        b = _hole(adresse, mappe)[1]
    erwartet = {"Grobprüfung bestanden": ("bestanden", 0.91, 0.65, "Grobprüfung bestanden."),
                "durchgefallen": ("durchgefallen", 0.31, 0.65, "Die Geometrieprüfung ist nicht bestanden.")}
    assert (b["zeichen"], b["score"], b["schwelle"], b["satz"]) == erwartet.get(
        wort, (wort.replace(" ", "-"), None, None, grund))
    assert _abdruck(mappe) == stand, "Ansehen ändert nichts in der Mappe"


def test_der_satz_zu_nicht_beurteilbar_behauptet_keine_ursache():
    assert kette.SATZ_NUR_MIT_TRENNHILFE == (
        "Die Prüfung kann bei diesem Bild nicht entscheiden, ob das Haus stimmt. "
        "Ein möglicher Grund ist gemalter Boden vor dem Haus.")


def test_die_unterlage_traegt_dasselbe_wort_wie_ihr_eigenes_bild(server_modul, fall, tab):  # noqa: F811
    mappe, wort, _, grund = fall
    p = projekt.oeffne(mappe)["projekt"]
    unten = p["bilder"][1]
    p["bilder"][2]["basis"] = {"bild": unten["bild"], "grund": grund,
                               "geometrie_bestanden": unten["geometrie_bestanden"]}
    projekt.speichere(p, mappe)
    with _Flaeche(server_modul, mappe) as adresse:
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        text = tab.werte("document.querySelectorAll('#bilder > .bild')[2].querySelector('.basis').innerText")
    assert f"{unten['bild']} — dieses Bild: {wort}." in text, text


@pytest.mark.parametrize("schema", ("light", "dark"))
@pytest.mark.parametrize("breite", (320, 390, 1440))
def test_am_bild_ist_nichts_abgeschnitten(server_modul, fall, tab, breite, schema):  # noqa: F811
    with _Flaeche(server_modul, fall[0]) as adresse:
        tab.fenster(breite, 900)
        tab.rufe("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": schema}])
        tab.gehe(adresse)
        tab.warte_auf(FERTIG)
        # Kopf und Werkzeugzeile der Skizze brechen nicht um und machen die ganze Seite
        # breit, schon vor A1593. Ohne sie wird das Bild so schmal wie das Fenster. Das Ausblenden
        # fällt mit A1508 weg; bis dahin passt die ganze Seite erst ab rund 940 Punkten ins Fenster.
        tab.werte("document.querySelectorAll('header, main > *').forEach(e => { "
                  "if (!e.querySelector('#bilder')) e.style.display = 'none'; })")
        assert tab.werte("document.documentElement.scrollWidth <= innerWidth")
        zu_weit = tab.werte("""[...document.querySelectorAll('#bilder .auflage, #bilder .zeichen')].filter(e => {
          const r = e.getBoundingClientRect(), a = (e.closest('.rahmen') || e.parentElement).getBoundingClientRect();
          return e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1
            || r.top < a.top - 1 || r.bottom > a.bottom + 1 || r.left < 0 || r.right > innerWidth + 1;
        }).map(e => e.innerText)""")
    assert zu_weit == []
