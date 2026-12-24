"""«Striche folgen ihrer Mappe» (A1558): Beim Mitnehmen in die umbenannte Mappe liegt jeder Strich nur einmal da,
und nach jeder Antwort auf die Rückfrage wird weiter gesichert."""
import json
import time

import pytest

from test_a1285_bericht_knopf import _mappe, server_modul  # noqa: F401
from test_a1483_striche import (ABLEGEN, BLEIBEN, OFFEN, PUNKTE, RUHT, VERWERFEN, _antworte, _klicke, _oeffne,
                                _taste, _zeichne, _ziehe)
from test_a1523_striche_bleiben import (ANGEBOTE, ZEIGEN, _gespeichert, _seite, _stuerze_ab, dienst,  # noqa: F401
                                        frisch)
from test_a1558_striche_mappe import _kopie, _setze_angelegt

LANGSAM = """(() => { const echt = globalThis.fetch; globalThis.fetch = async (weg, ...r) => {
  if (/%s/.test(weg)) await new Promise((f) => setTimeout(f, 1500)); return echt(weg, ...r); }; })()"""


def test_hier_bleiben_waehrend_nachgesehen_wird(frisch, dienst):  # noqa: F811
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        _zeichne(tab)
        _gespeichert(tab)
        neu = mappe.rename(mappe.with_name("Neu"))
        tab.werte(LANGSAM % "nachsehen=1")
        _oeffne(tab, neu)
        _antworte(tab, ABLEGEN)
        time.sleep(1)
        _antworte(tab, BLEIBEN)
        time.sleep(4)
        _zeichne(tab)
        time.sleep(1)
        _gespeichert(tab, 1)


def test_misslingt_das_oeffnen_und_die_seite_wird_dabei_verdeckt(frisch, dienst):  # noqa: F811
    adresse, mappe = dienst
    with _seite(frisch, adresse) as tab:
        n = _zeichne(tab)
        _gespeichert(tab)
        neu = mappe.rename(mappe.with_name("Neu"))
        tab.werte("""(() => { const echt = globalThis.fetch; globalThis.fetch = async (weg, ...r) => {
          if (!/projekt\\?ordner=/.test(weg)) return echt(weg, ...r);
          await new Promise((f) => setTimeout(f, 1500));
          return new Response(JSON.stringify({fehler: 'gerade nicht'})); }; })()""")
        _oeffne(tab, neu)
        _antworte(tab, ABLEGEN)
        tab.warte_auf("zwischen.abgegeben !== null")
        tab.werte("window.dispatchEvent(new Event('pagehide'))")
        tab.warte_auf("document.getElementById('stand').textContent === 'gerade nicht'")
        time.sleep(1)
        _gespeichert(tab, 1)
        assert tab.werte(PUNKTE) == n


def test_eine_beschaedigte_mappe_ist_nicht_umbenannt(frisch, dienst):  # noqa: F811
    adresse, mappe = dienst
    kopie = _kopie(mappe)
    with _seite(frisch, adresse) as tab:
        n = _zeichne(tab)
        _gespeichert(tab)
        (mappe / "projekt.json").write_text("{")
        _oeffne(tab, kopie)
        _antworte(tab, ABLEGEN)
        tab.warte_auf("document.getElementById('strichfragegrund').textContent.startsWith('Nicht abgelegt')")
        assert tab.werte(OFFEN) and tab.werte(PUNKTE) == n


# ================================================= Nach JEDER Antwort auf die Rückfrage wird weiter gesichert

SCHEITERT = """(() => { const echt = globalThis.fetch; globalThis.fetch = async (weg, ...r) =>
  /projekt\\?ordner=/.test(weg) ? new Response(JSON.stringify({fehler: 'gerade nicht'})) : echt(weg, ...r); })()"""
GRUND = "document.getElementById('strichfragegrund').textContent.startsWith('Nicht abgelegt')"


def _bleiben(tab, mappe, andere):
    _oeffne(tab, andere)
    _antworte(tab, BLEIBEN)
    return mappe


def _esc(tab, mappe, andere):
    _oeffne(tab, andere)
    tab.warte_auf(OFFEN)
    _taste(tab, "Escape", 27)
    return mappe


def _verwerfen(tab, mappe, andere):
    _oeffne(tab, andere)
    _antworte(tab, VERWERFEN)
    return andere


def _ablegen(tab, mappe, andere):
    _oeffne(tab, andere)
    _antworte(tab, ABLEGEN)
    return andere


def _ablegen_scheitert(tab, mappe, andere):
    weg = mappe.rename(mappe.with_name("Weg"))
    _oeffne(tab, andere)
    _antworte(tab, ABLEGEN)
    tab.warte_auf(GRUND)
    _antworte(tab, BLEIBEN)
    return weg.rename(mappe)


def _umbenannt(tab, mappe, andere):
    neu = mappe.rename(mappe.with_name("Neu"))
    _oeffne(tab, neu)
    _antworte(tab, ABLEGEN)
    return neu


def _umbenannt_oeffnen_scheitert(tab, mappe, andere):
    neu = mappe.rename(mappe.with_name("Neu"))
    tab.werte(SCHEITERT)
    _oeffne(tab, neu)
    _antworte(tab, ABLEGEN)
    tab.warte_auf("document.getElementById('stand').textContent === 'gerade nicht'")
    return neu.rename(mappe)


def _bleiben_beim_nachsehen(tab, mappe, andere):
    neu = mappe.rename(mappe.with_name("Neu"))
    tab.werte(LANGSAM % "nachsehen=1")
    _oeffne(tab, neu)
    _antworte(tab, ABLEGEN)
    time.sleep(0.8)
    _antworte(tab, BLEIBEN)
    time.sleep(4)
    return neu.rename(mappe)


def _bleiben_und_noch_einmal(tab, mappe, andere):
    """Die späte Antwort auf die erste Frage trifft auf die zweite."""
    neu = mappe.rename(mappe.with_name("Neu"))
    tab.werte(LANGSAM % "nachsehen=1")
    _oeffne(tab, neu)
    _antworte(tab, ABLEGEN)
    time.sleep(0.8)
    _antworte(tab, BLEIBEN)
    tab.warte_auf(f"!({OFFEN})")
    _oeffne(tab, neu)
    tab.warte_auf(OFFEN)
    time.sleep(4)
    assert tab.werte(OFFEN), "die zweite Frage hat sich selbst beantwortet"
    _antworte(tab, BLEIBEN)
    return neu.rename(mappe)


@pytest.mark.parametrize("ausgang", [
    _bleiben, _esc, _verwerfen, _ablegen, _ablegen_scheitert, _umbenannt, _umbenannt_oeffnen_scheitert,
    _bleiben_beim_nachsehen, _bleiben_und_noch_einmal], ids=lambda f: f.__name__.strip("_"))
def test_danach_wird_weiter_gesichert(frisch, dienst, ausgang):  # noqa: F811
    """Antworten, weiterzeichnen, die Seite stirbt: Alles, was auf der Tafel stand, wird wieder angeboten."""
    adresse, mappe = dienst
    andere = _mappe(mappe.parent, "Andere")
    _setze_angelegt(andere, "2030-01-01T00:00:00Z")
    with _seite(frisch, adresse) as tab:
        erste = _zeichne(tab, hoehe=0.3)
        _gespeichert(tab)
        offen = ausgang(tab, mappe, andere)
        tab.warte_auf(f"!({OFFEN}) && {RUHT}")
        if offen != mappe:
            tab.warte_auf(f"zielMappe() === {json.dumps(str(offen))}")
        tab.warte_auf("!tafel.wechselt")
        vorher = tab.werte(PUNKTE)
        for hoehe in (0.7, 0.9):                     # zwei: nicht so viele Punkte wie der erste allein
            _ziehe(tab, hoehe=hoehe)
        alles = tab.werte(PUNKTE)
        assert alles > vorher, "der neue Strich kam nicht an"
        time.sleep(1.5)
        _stuerze_ab(tab)
    with _seite(frisch, adresse) as tab:
        if offen != mappe:
            _oeffne(tab, offen)
            tab.warte_auf(f"zielMappe() === {json.dumps(str(offen))} && {RUHT}")
        tab.warte_auf(f"{ANGEBOTE} > 0")
        gefunden = []
        for uebrig in reversed(range(tab.werte(ANGEBOTE))):
            _klicke(tab, ZEIGEN)
            tab.warte_auf(f"{PUNKTE} > 0 && {ANGEBOTE} === {uebrig}")
            gefunden.append(tab.werte(PUNKTE))
            _klicke(tab, "#leeren")
            tab.warte_auf(f"{PUNKTE} === 0")
        assert alles in gefunden
        assert ausgang is not _umbenannt or erste in gefunden, "die mitgenommenen Striche sind weg"
