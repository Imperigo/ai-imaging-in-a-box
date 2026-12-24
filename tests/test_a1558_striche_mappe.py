"""A1558 «Striche folgen ihrer Mappe» — nicht abgelegte Striche finden ihre Mappe auch nach dem Umbenennen.

Erkannt wird die Mappe an ihrem Feld «angelegt», nicht am Pfad. Eine Kopie trägt dasselbe Feld: Auch
dort werden die Striche angeboten, mit dem Namen der Mappe, in der sie entstanden, und nie von selbst gezeigt.

Gefahren in Chromium gegen den echten Server, mit echten Mauseingaben.
"""
from __future__ import annotations

import json
import shutil
import time

import pytest

from aiimaging import projekt
from test_a1285_bericht_knopf import _mappe, server_modul  # noqa: F401
from test_a1483_striche import PUNKTE, RUHT, _bilder, _klicke, _oeffne, _skizzen
from test_a1523_striche_bleiben import (ANGEBOT, ANGEBOTE, ZEIGEN, _bietet_nichts_an, _gespeichert,  # noqa: F401
                                        _hinterlasse, _seite, _stuerze_ab, dienst, frisch)

#: Aus dem Zwischenstand machen, was die Seite vor A1558 schrieb.
WIE_FRUEHER = """new Promise((fertig) => {
  const auf = indexedDB.open('visbox-skizzen');
  auf.onsuccess = () => {
    const gang = auf.result.transaction('striche', 'readwrite'), laden = gang.objectStore('striche');
    const alle = laden.getAll();
    alle.onsuccess = () => { for (const e of alle.result) { delete e.angelegt; laden.put(e); } };
    gang.oncomplete = () => { auf.result.close(); fertig(alle.result.length); };
  };
})"""


def _setze_angelegt(mappe, zeit: str | None) -> None:
    """Der Zeitpunkt der Mappe, damit zwei in derselben Sekunde gebaute sich unterscheiden."""
    datei = mappe / projekt.PROJEKTDATEI
    p = json.loads(datei.read_text(encoding="utf-8"))
    p["angelegt"] = zeit
    if zeit is None:
        del p["angelegt"]
    datei.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")


def _angeboten_und_geholt(tab, mappe, n: int) -> None:
    """Angeboten, nicht aufgedrängt, auf Klick da und in genau diese Mappe abzulegen."""
    tab.warte_auf(f"{ANGEBOTE} === 1")
    assert tab.werte(PUNKTE) == 0, "aufgedrängt"
    _klicke(tab, ZEIGEN)
    tab.warte_auf(f"{PUNKTE} === {n}")
    tab.warte_auf(f"{ANGEBOTE} === 0")
    _klicke(tab, "#skizzeAblegen")
    tab.warte_auf(f"{PUNKTE} === 0")
    _gespeichert(tab, 0)
    assert len(_skizzen(mappe)) == 1


# =================================================== Satz 2: umbenannt oder über einen Verweis geöffnet

def test_nach_dem_umbenennen_werden_sie_angeboten(frisch, dienst):
    adresse, mappe = dienst
    n = _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        neu = mappe.rename(mappe.with_name("Atelier Umbau"))
        _oeffne(tab, neu)
        tab.warte_auf("offenerOrdner.endsWith('Atelier Umbau')")
        tab.warte_auf(f"{ANGEBOTE} === 1")
        assert "Aus der Mappe «Atelier»." in tab.werte(ANGEBOT)
        assert str(mappe) not in tab.werte(ANGEBOT)
        _angeboten_und_geholt(tab, neu, n)


def test_ueber_einen_verweis_werden_sie_angeboten(frisch, dienst):
    adresse, mappe = dienst
    n = _hinterlasse(frisch, adresse)
    verweis = mappe.with_name("Verweis")
    verweis.symlink_to(mappe, target_is_directory=True)
    with _seite(frisch, adresse) as tab:
        _oeffne(tab, verweis)
        tab.warte_auf("offenerOrdner.endsWith('Verweis')")
        tab.warte_auf(RUHT)
        _angeboten_und_geholt(tab, mappe, n)


# ==================================================================== Satz 3: eine neue am alten Pfad

def test_eine_neue_mappe_am_alten_pfad_bekommt_nichts(frisch, dienst):
    adresse, mappe = dienst
    n = _hinterlasse(frisch, adresse)
    alt = mappe.rename(mappe.with_name("Atelier alt"))
    _mappe(mappe.parent, mappe.name)
    _setze_angelegt(mappe, "2030-01-01T00:00:00Z")
    with _seite(frisch, adresse) as tab:
        _bietet_nichts_an(tab)
        _gespeichert(tab, 1)                               # und verloren ist nichts
        _oeffne(tab, alt)
        _angeboten_und_geholt(tab, alt, n)
    assert _skizzen(mappe) == []


# ================================================================================ Satz 4: die Kopie

def _kopie(mappe):
    andere = mappe.with_name("Kopie")
    shutil.copytree(mappe, andere)
    return andere


def test_in_der_kopie_nur_angeboten_mit_dem_namen_der_ersten(frisch, dienst):
    adresse, mappe = dienst
    andere = _kopie(mappe)
    _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        for offen in (andere, mappe, andere):
            _oeffne(tab, offen)
            tab.warte_auf(RUHT)
            tab.warte_auf(f"{ANGEBOTE} === 1")
            assert "Aus der Mappe «Atelier»." in tab.werte(ANGEBOT)
            time.sleep(1)
            assert tab.werte(PUNKTE) == 0, "von selbst gezeigt"
    assert _skizzen(andere) == _skizzen(mappe) == []


def test_scheitert_das_ablegen_in_der_kopie_bleiben_sie(frisch, dienst):
    """Erst wenn die Zeichnung wirklich in einer Mappe liegt, geht der Zwischenstand."""
    adresse, mappe = dienst
    andere = _kopie(mappe)
    n = _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        _oeffne(tab, andere)
        tab.warte_auf(f"{ANGEBOTE} === 1")
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} === {n} && {ANGEBOTE} === 0")
        tab.werte("""(() => { const echt = globalThis.fetch;
          globalThis.fetch = (weg, ...r) => String(weg).startsWith('/api/skizze')
            ? Promise.resolve(new Response(JSON.stringify({fehler: 'Platte voll'}))) : echt(weg, ...r); })()""")
        _klicke(tab, "#skizzeAblegen")
        tab.warte_auf("document.getElementById('stand').textContent.includes('Platte voll')")
        time.sleep(0.5)
        _gespeichert(tab, 1)
        assert tab.werte(PUNKTE) == n
        _stuerze_ab(tab)
    assert _skizzen(andere) == []
    with _seite(frisch, adresse) as tab:                   # auch die erste bietet sie wieder an
        _oeffne(tab, mappe)
        tab.warte_auf(RUHT)
        _angeboten_und_geholt(tab, mappe, n)
        _oeffne(tab, andere)
        _bietet_nichts_an(tab)                             # abgelegt ist abgelegt


# ======================================================================= Satz 5: was von früher liegt

def test_von_frueher_weiter_am_alten_pfad(frisch, dienst):
    adresse, mappe = dienst
    andere = _kopie(mappe)
    n = _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        assert tab.werte(WIE_FRUEHER) == 1
        _oeffne(tab, andere)
        _bietet_nichts_an(tab)
        _oeffne(tab, mappe)
        _angeboten_und_geholt(tab, mappe, n)


def test_eine_mappe_ohne_zeitpunkt_gilt_am_pfad(frisch, dienst):
    adresse, mappe = dienst
    _setze_angelegt(mappe, None)
    andere = _kopie(mappe)
    n = _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        _oeffne(tab, andere)
        _bietet_nichts_an(tab)
        _oeffne(tab, mappe)
        _angeboten_und_geholt(tab, mappe, n)


# ========================================================================= woran die Mappe erkannt wird

def test_der_dienst_nennt_den_zeitpunkt_der_mappe(server_modul, tmp_path):  # noqa: F811
    mappe = _mappe(tmp_path)
    vorher = (mappe / projekt.PROJEKTDATEI).read_bytes()
    zeit = server_modul.sicht(mappe)["angelegt"]
    assert zeit == projekt.oeffne(mappe)["projekt"]["angelegt"]
    assert server_modul.sicht(mappe.rename(tmp_path / "Neu"))["angelegt"] == zeit
    assert (tmp_path / "Neu" / projekt.PROJEKTDATEI).read_bytes() == vorher, "das Format bleibt"


@pytest.mark.parametrize("kaputt", [7, ["x"], {"a": 1}, ""])
def test_ein_kaputter_zeitpunkt_ist_keiner(server_modul, tmp_path, kaputt):  # noqa: F811
    mappe = _mappe(tmp_path)
    _setze_angelegt(mappe, kaputt)
    assert server_modul.sicht(mappe)["angelegt"] is None
