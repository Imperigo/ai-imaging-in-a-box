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
from test_a1483_striche import (ABLEGEN, BLEIBEN, OFFEN, PUNKTE, RUHT, _antworte, _bilder, _klicke, _oeffne,
                                _skizzen, _zeichne)
from test_a1523_striche_bleiben import (ANGEBOT, ANGEBOTE, WEG, ZEIGEN, _bietet_nichts_an, _gespeichert,  # noqa: F401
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


def test_verliert_die_mappe_ihren_zeitpunkt_gilt_der_pfad(frisch, dienst):
    adresse, mappe = dienst
    n = _hinterlasse(frisch, adresse)
    _setze_angelegt(mappe, None)
    with _seite(frisch, adresse) as tab:
        _angeboten_und_geholt(tab, mappe, n)


# ======================================================== Runde 2: das Angebot stand schon vor dem Wechsel

@pytest.mark.parametrize("wie", ["umbenannt", "kopie", "verweis"])
def test_wieder_anzeigen_wirkt_auch_nach_dem_wechsel(frisch, dienst, wie):
    """Text und Kennung sind in beiden Mappen gleich: Blieb der alte Knopf stehen, tat er nichts."""
    adresse, mappe = dienst
    n, neu = _hinterlasse(frisch, adresse), mappe.with_name("Zweite")
    if wie == "kopie":
        shutil.copytree(mappe, neu)
    if wie == "verweis":
        neu.symlink_to(mappe, target_is_directory=True)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        if wie == "umbenannt":
            mappe.rename(neu)
        _oeffne(tab, neu)
        tab.warte_auf("offenerOrdner.endsWith('Zweite')")
        tab.warte_auf(RUHT)
        time.sleep(1.5)                                    # das neue Angebot ist zusammengestellt
        _angeboten_und_geholt(tab, neu, n)


# =================================================== Runde 2: umbenannt, während die Striche auf der Tafel liegen

def test_bei_offener_seite_umbenannt_kommen_sie_mit(frisch, dienst):
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        n = _zeichne(tab)
        _gespeichert(tab)
        neu = mappe.rename(mappe.with_name("Neu"))
        _oeffne(tab, neu)
        _antworte(tab, ABLEGEN)
        tab.warte_auf("offenerOrdner.endsWith('Neu')")
        _angeboten_und_geholt(tab, neu, n)


def test_misslingt_das_oeffnen_dabei_bleibt_alles_wie_es_war(frisch, dienst):
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        n = _zeichne(tab)
        _gespeichert(tab)
        neu = mappe.rename(mappe.with_name("Neu"))
        tab.werte("""(() => { const echt = globalThis.fetch;
          globalThis.fetch = (weg, ...r) => /projekt\\?ordner=/.test(weg)
            ? Promise.resolve(new Response(JSON.stringify({fehler: 'gerade nicht'}))) : echt(weg, ...r); })()""")
        _oeffne(tab, neu)
        _antworte(tab, ABLEGEN)
        tab.warte_auf("document.getElementById('stand').textContent === 'gerade nicht'")
        time.sleep(1)
        assert tab.werte(PUNKTE) == n
        _gespeichert(tab, 1)                               # einmal, nicht zweimal


@pytest.mark.parametrize("wie", ["gleicher Tag", "alte noch da"])
def test_mitgenommen_wird_nur_in_dieselbe_mappe(frisch, dienst, wie):
    """Eine andere vom selben Tag ist nicht die umbenannte, und eine Kopie neben der ersten auch nicht."""
    adresse, mappe = dienst
    _setze_angelegt(mappe, "2030-01-01T08:00:00Z")
    andere = _kopie(mappe)
    if wie == "gleicher Tag":
        _setze_angelegt(andere, "2030-01-01T08:00:01Z")
    with _seite(frisch, adresse) as tab:
        n = _zeichne(tab)
        _gespeichert(tab)
        if wie == "gleicher Tag":
            mappe.rename(mappe.with_name("Neu"))
        else:
            tab.werte("""(() => { const echt = globalThis.fetch;
              globalThis.fetch = (weg, ...r) => String(weg).startsWith('/api/skizze')
                ? Promise.resolve(new Response(JSON.stringify({fehler: 'Platte voll'}))) : echt(weg, ...r); })()""")
        _oeffne(tab, andere)
        _antworte(tab, ABLEGEN)
        tab.warte_auf("document.getElementById('strichfragegrund').textContent.startsWith('Nicht abgelegt')")
        assert tab.werte(OFFEN)
        _antworte(tab, BLEIBEN)
        assert tab.werte(PUNKTE) == n and not tab.werte("offenerOrdner.endsWith('Kopie')")


def test_zwei_mappen_vom_selben_tag_sind_zwei(frisch, dienst):
    adresse, mappe = dienst
    _setze_angelegt(mappe, "2030-01-01T08:00:00Z")
    andere = _kopie(mappe)
    _setze_angelegt(andere, "2030-01-01T08:00:01Z")
    n = _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        _oeffne(tab, andere)
        _bietet_nichts_an(tab)
        _oeffne(tab, mappe)
        _angeboten_und_geholt(tab, mappe, n)


# ==================================================================== Nachtrag: «Verwerfen» sagt, wo es gilt

KNOPF = f"document.querySelector('{WEG}').textContent"


@pytest.mark.parametrize("wo", ["Kopie", "Archiv/Atelier"])
def test_verwerfen_sagt_vorher_dass_es_auch_dort_gilt(frisch, dienst, wo):
    adresse, mappe = dienst
    andere = mappe.parent / wo
    shutil.copytree(mappe, andere)
    _hinterlasse(frisch, adresse)
    with _seite(frisch, adresse) as tab:
        tab.warte_auf(f"{ANGEBOTE} === 1")
        assert tab.werte(KNOPF) == "Verwerfen" and "auch dort weg" not in tab.werte(ANGEBOT)
        _oeffne(tab, andere)
        tab.warte_auf(f"{ANGEBOTE} === 1 && {KNOPF} === 'Überall verwerfen'")
        satz = tab.werte(ANGEBOT)
        assert "Aus der Mappe «Atelier»" in satz and "Verwirfst du sie, sind sie auch dort weg." in satz
        assert ("an einem anderen Ort" in satz) == (wo != "Kopie")
        assert str(mappe.parent) not in tab.werte("document.getElementById('zwischenstaende').textContent")
        _klicke(tab, WEG)
        _gespeichert(tab, 0)
        _oeffne(tab, mappe)
        _bietet_nichts_an(tab)


def test_ueber_einen_verweis_ist_es_dieselbe_mappe(frisch, dienst):
    adresse, mappe = dienst
    _hinterlasse(frisch, adresse)
    verweis = mappe.with_name("Verweis")
    verweis.symlink_to(mappe, target_is_directory=True)
    with _seite(frisch, adresse) as tab:
        _oeffne(tab, verweis)
        tab.warte_auf("offenerOrdner.endsWith('Verweis')")
        tab.warte_auf(f"{ANGEBOTE} === 1")
        time.sleep(1.5)
        assert tab.werte(KNOPF) == "Verwerfen" and "auch dort weg" not in tab.werte(ANGEBOT)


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
