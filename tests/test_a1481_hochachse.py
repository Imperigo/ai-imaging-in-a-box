"""A1481 «Neue Datei, richtige Hochachse»: Nach dem Ersetzen gilt die Achse der neuen Datei, oder die
Visbox fragt, auf der Web-Seite und in der Knotenansicht mit demselben Satz und denselben Knöpfen.

Der Fund (Gegenlesung A1423, H1 und H2): «Z oben» der alten Datei galt auch für eine IFC, die Y nennt;
die Knotenansicht schwieg. Dass ``GET /api/projekt`` erst antwortet, wenn die Mappe vermerkt ist, gilt seit
A1471 und steht hier als Wächter.

Gefahren gegen den echten ``server.py``; der Umwandler ist der Stellvertreter aus A1421, sein Bericht
nennt die Achse.
"""
from __future__ import annotations

import json
import struct
import time
import urllib.parse
from contextlib import contextmanager

import pytest

import test_a1423_wohin as a1423
from aiimaging import projekt
from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1339_gleicher_name import (FENSTER, _antworte, _knotenansicht, _lade, _ruf, _stand,
                                      _waehle_datei, browser, haeuser)  # noqa: F401
from test_a1421_fehlende_bauteile import IFC, umwandler  # noqa: F401
from test_a1423_wohin import lage  # noqa: F401

NEU = "neubau.ifc"
FRAGE_Z = ("Beim bisherigen Modell hast du Z oben gewählt. Die neue Datei wurde beim Umwandeln mit Y oben "
           "gespeichert, und so wird jetzt gerechnet.")
KNOEPFE_Y = ["Y oben behalten", "Zu Z oben wechseln"]


def _p(mappe) -> dict:
    return projekt.oeffne(mappe)["projekt"]


def _stelle(mappe, achse=None, **einfuhr) -> None:
    """Die Mappe vor dem Ersetzen: die Angabe des Architekten und was die alte Datei nannte."""
    p = _p(mappe)
    p["einstellungen"].pop("up_axis", None)
    if achse:
        p["einstellungen"]["up_axis"] = achse
    p["import"].update(einfuhr)
    projekt.speichere(p, mappe)


def _ersetze(adresse, inhalt, name) -> None:
    assert _lade(adresse, inhalt, name)["stand"] == "fehler"       # gefragt wird, in welche Mappe (A1423)
    assert _antworte(adresse, "neue_fassung")[0] == 202
    laden = _stand(adresse)["laden"]
    assert laden["stand"] == "geladen", laden


def _oben(adresse) -> tuple[dict | None, dict | None]:
    """Was die Web-Seite und was die Knotenansicht dazu bekommt."""
    return _ruf(adresse, "api/projekt")[1]["oben"], _ruf(adresse, "knoten/mappe")[1].get("oben")


def _gleich(adresse) -> dict:
    seite, knoten = _oben(adresse)
    assert seite and knoten, (seite, knoten)
    assert {k: v for k, v in knoten.items() if k != "angabe"} == seite
    return seite


def _setze(adresse, **wunsch) -> tuple[int, dict]:
    return _ruf(adresse, "api/einstellungen", json.dumps(wunsch).encode(), {"Content-Type": "application/json"})


def _von(glb: bytes, erzeuger: str) -> bytes:
    """Dieselbe glb, geschrieben von diesem Programm."""
    laenge = struct.unpack_from("<I", glb, 12)[0]
    js = json.loads(glb[20:20 + laenge])
    js["asset"]["generator"] = erzeuger
    neu = json.dumps(js).encode()
    neu += b" " * (-len(neu) % 4)
    rest = glb[20 + laenge:]
    return struct.pack("<4sII", b"glTF", 2, 20 + len(neu) + len(rest)) + struct.pack("<I4s", len(neu), b"JSON") + neu + rest


# ---------------------------------------------------------------------------- Satz 1

def test_die_achse_der_neuen_datei_gilt_und_es_wird_gefragt(lage, umwandler):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    _ersetze(adresse, IFC, NEU)
    p = _p(mappe)
    assert "up_axis" not in p["einstellungen"] and p["import"]["hochachse"] == "Y"
    assert p["einstellungen"]["prompt"] == "Seehaus" and len(p["bilder"]) == 2
    oben = _gleich(adresse)
    assert oben["satz"].startswith(FRAGE_Z) and oben["achse"] == "Y" and oben["aus_der_datei"]
    assert [k["text"] for k in oben["knoepfe"]] == KNOEPFE_Y


def test_dieselbe_achse_fragt_nicht(lage, umwandler):
    adresse, mappe, _ = lage
    umwandler()
    _ersetze(adresse, IFC, NEU)                                     # «Umbau» hat Y angegeben
    assert _p(mappe)["einstellungen"]["up_axis"] == "Y" and _oben(adresse) == (None, None)


def test_ohne_angabe_gilt_die_neue_ohne_frage(lage, umwandler):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, hochachse="Z", hochachse_steht_fest=True)        # die alte kam aus der Datei
    _ersetze(adresse, IFC, NEU)
    assert "up_axis" not in _p(mappe)["einstellungen"] and _oben(adresse) == (None, None)


def test_nennt_die_neue_keine_bleibt_die_angabe_und_es_steht_da(lage, haeuser):
    adresse, mappe, _ = lage
    _stelle(mappe, "Z")
    _ersetze(adresse, haeuser[1], "neubau.glb")
    assert _p(mappe)["einstellungen"]["up_axis"] == "Z"
    oben = _gleich(adresse)
    assert oben["satz"].startswith("Gerechnet wird weiter mit Z oben, wie beim bisherigen Modell angegeben. "
                                   "Die neue Datei nennt keine Hochachse."), oben
    assert not oben["aus_der_datei"] and not oben["frage"] and not oben["warnung"] and [k["achse"] for k in oben["knoepfe"]] == ["Z", "Y"]


def test_widerspricht_die_messung_der_angabe_wird_gefragt(lage, haeuser):
    adresse, mappe, _ = lage
    _stelle(mappe, "Z")
    _ersetze(adresse, haeuser[0], "neubau.glb")                      # mit Gelände: gemessen ist Y
    assert _p(mappe)["einstellungen"]["up_axis"] == "Z"
    oben = _gleich(adresse)
    assert oben["frage"] and oben["warnung"] and "Gemessen am Gelände ist aber Y oben." in oben["satz"]


def test_nennt_eine_glb_ihre_achse_ueber_ihren_erzeuger_gilt_sie(lage, haeuser):
    """An glb aus KosmoOrbit ist Y oben gemessen (``herkunft.GEMESSEN``)."""
    adresse, mappe, _ = lage
    _stelle(mappe, "Z")
    _ersetze(adresse, _von(haeuser[1], "KosmoOrbit V1"), "neubau.glb")
    p = _p(mappe)
    assert "up_axis" not in p["einstellungen"]
    assert (p["import"]["hochachse"], p["import"]["hochachse_steht_fest"]) == ("Y", True)
    oben = _gleich(adresse)
    assert oben["frage"] and oben["satz"].startswith(
        "Beim bisherigen Modell hast du Z oben gewählt. Die neue Datei nennt Y oben, und so wird jetzt gerechnet.")
    assert _setze(adresse, ordner=str(mappe), einstellungen={"up_axis": "Z"})[0] == 200
    assert "Die Datei nennt Y oben." in _gleich(adresse)["satz"]


def test_was_nur_in_einer_datei_stand_heisst_nie_gewaehlt(lage, haeuser, umwandler):
    adresse, mappe, _ = lage
    _stelle(mappe, hochachse="Y", hochachse_steht_fest=True)
    _ersetze(adresse, haeuser[1], "neubau.glb")
    umwandler(up_axis="Z")
    _ersetze(adresse, IFC, NEU)
    assert _p(mappe)["import"]["hochachse"] == "Z" and _oben(adresse) == (None, None)


def test_stand_die_alte_nur_in_der_datei_wird_gefragt_und_nichts_still_uebernommen(lage, haeuser):
    adresse, mappe, _ = lage
    _stelle(mappe, hochachse="Y", hochachse_steht_fest=True)
    _ersetze(adresse, haeuser[1], "neubau.glb")
    assert "up_axis" not in _p(mappe)["einstellungen"]
    oben = _gleich(adresse)
    assert oben["achse"] is None and oben["knoepfe"]
    assert oben["satz"].startswith("Beim bisherigen Modell war Y oben, die neue Datei nennt keine Hochachse.")


def test_modell_und_achse_wechseln_in_einem_speichern(lage, umwandler, monkeypatch):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    staende, echt = [], projekt.speichere

    def mitschreiben(p, wurzel, *a, **k):
        pfad = echt(p, wurzel, *a, **k)
        d = _p(mappe)
        staende.append((d["import"].get("hochachse_steht_fest"), d["einstellungen"].get("up_axis")))
        return pfad

    monkeypatch.setattr(projekt, "speichere", mitschreiben)
    _ersetze(adresse, IFC, NEU)
    assert staende and set(staende) <= {(False, "Z"), (None, "Z"), (True, None)}, staende
    assert staende[-1] == (True, None)


def test_scheitert_das_speichern_bleiben_modell_und_achse(lage, umwandler, monkeypatch):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    vorher = (mappe / projekt.PROJEKTDATEI).read_bytes()
    assert _lade(adresse, IFC, NEU)["stand"] == "fehler"

    def voll(*a, **k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(projekt, "speichere", voll)
    assert _antworte(adresse, "neue_fassung")[0] == 202
    assert _stand(adresse)["laden"]["stand"] == "fehler"
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher


# ---------------------------------------------------------------------------- Satz 2

@pytest.mark.parametrize("achse,danach", [("Y", None), ("Z", "Gerechnet wird mit Z oben, wie angegeben.")])
def test_eine_antwort_beendet_die_frage(lage, umwandler, achse, danach):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    _ersetze(adresse, IFC, NEU)
    ansicht = _ruf(adresse, "knoten/mappe")[1]
    wunsch = {"ort": ansicht["ort"], "einstellungen": {"up_axis": achse}, "gesehen": {"up_axis": ansicht["oben"]["angabe"]}}
    assert _setze(adresse, **wunsch)[0] == 200
    p = _p(mappe)
    assert p["einstellungen"]["up_axis"] == achse and "hochachse_vorher" not in p["import"]
    if danach:
        assert _gleich(adresse)["satz"].startswith(danach)
        code, d = _setze(adresse, **wunsch | {"einstellungen": {"up_axis": "Y"}})     # aus einem alten Fenster
        assert code == 409 and "up_axis" in d["geaendert"] and _p(mappe)["einstellungen"]["up_axis"] == "Z"
    else:
        assert _oben(adresse) == (None, None)


@pytest.mark.parametrize("ort", ["unbekannt", "", None, 7, ["x"]])
def test_ein_unbekanntes_kennzeichen_aendert_keine_mappe(lage, ort):
    adresse, mappe, _ = lage
    vorher = (mappe / projekt.PROJEKTDATEI).read_bytes()
    code, d = _setze(adresse, ort=ort, einstellungen={"up_axis": "Z"})
    assert code == 409 and "Nichts ist geändert" in d["fehler"]
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher


def test_ein_gekoppeltes_geraet_waehlt_nur_wo_es_lesen_darf(lage, server_modul, monkeypatch):
    adresse, mappe, _ = lage
    ort = _ruf(adresse, "knoten/mappe")[1]["ort"]
    klasse = server_modul.Flaeche
    monkeypatch.setattr(klasse, "_am_rechner", lambda self: False)
    bekannt = klasse._bekannte_mappen
    vorher = (mappe / projekt.PROJEKTDATEI).read_bytes()
    monkeypatch.setattr(klasse, "_bekannte_mappen", lambda self: [])
    assert _setze(adresse, ort=ort, einstellungen={"up_axis": "Z"})[0] == 404
    assert (mappe / projekt.PROJEKTDATEI).read_bytes() == vorher
    monkeypatch.setattr(klasse, "_bekannte_mappen", bekannt)
    assert _setze(adresse, ort=ort, einstellungen={"up_axis": "Z"})[0] == 200


def test_die_frage_bleibt_offen_wenn_vor_der_antwort_die_naechste_fassung_kommt(lage, umwandler):
    adresse, mappe, _ = lage
    _stelle(mappe, "Z")
    for name, teile in ((NEU, 72), ("neubau-2.ifc", 71)):
        umwandler(n_elements=teile)
        _ersetze(adresse, IFC + name.encode(), name)
        assert _gleich(adresse)["satz"].startswith(FRAGE_Z), name


def test_wer_andere_einstellungen_speichert_hat_nicht_geantwortet(lage, umwandler):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    _ersetze(adresse, IFC, NEU)
    assert _setze(adresse, ordner=str(mappe), einstellungen={"prompt": "Seehaus am Abend"})[0] == 200
    assert _gleich(adresse)["satz"].startswith(FRAGE_Z)


@contextmanager
def _seite(browser, adresse, groesse):
    tab, kennung = browser.neuer_tab()
    try:
        tab.fenster(*groesse)
        tab.gehe(adresse)
        tab.warte_auf("!!document.querySelector('#oben button')", 30)
        yield tab
    finally:
        browser.schliesse_tab(tab, kennung)


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
@pytest.mark.parametrize("wahl", ["Y", "Z"])
def test_seite_und_knoten_fragen_gleich_und_ein_klick_gilt(browser, lage, umwandler, tmp_path, wahl, groesse):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    datei = tmp_path / NEU
    datei.write_bytes(IFC)
    with _knotenansicht(browser, adresse, groesse) as tab:
        tab.warte_auf("!!document.querySelector('[data-testid=modell-mappe]')", 30)
        _waehle_datei(tab, datei)
        tab.warte_auf("!!document.querySelector('[data-testid=modell-antwort-neue_fassung]')", 30)
        tab.klicke("[data-testid=modell-antwort-neue_fassung]")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben]')", 30)       # von selbst
        knoten = json.loads(tab.werte("""JSON.stringify((() => {
          const d = document.querySelector('[data-testid=modell-oben]');
          const im = (e, r) => { const b = e.getBoundingClientRect(); return b.width > 0 && b.left >= r.left - 1
            && b.top >= r.top - 1 && b.right <= r.right + 1 && b.bottom <= r.bottom + 1; };
          const k = document.querySelector('[data-testid=modell-laden]'), koerper = k.parentElement.getBoundingClientRect();
          return {satz: d.querySelector('[data-testid=modell-oben-satz]').textContent,
            knoepfe: [...d.querySelectorAll('button[data-testid^=modell-oben-]')].map((b) => b.textContent),
            ganz: [...d.querySelectorAll('p, button')].every((e) => im(e, {left: 0, top: 0, right: innerWidth, bottom: innerHeight})),
            innen: k.children.length > 6 && [...k.children].filter((e) => !e.hidden).every((e) => im(e, koerper))}; })())"""))
        with _seite(browser, adresse, groesse) as seite:
            web = json.loads(seite.werte("""JSON.stringify({
              satz: document.querySelector('#oben > div').textContent,
              knoepfe: [...document.querySelectorAll('#oben button')].map((b) => b.textContent),
              zeile: document.getElementById('modell').textContent})"""))
        assert (knoten["satz"], knoten["knoepfe"]) == (web["satz"], web["knoepfe"])
        assert web["satz"].startswith(FRAGE_Z) and web["knoepfe"] == KNOEPFE_Y
        assert "Y oben" in web["zeile"] and "(angegeben)" not in web["zeile"]
        assert knoten["ganz"] and knoten["innen"], knoten
        tab.klicke(f"[data-testid=modell-oben-{wahl}]")
        tab.warte_auf("!document.querySelector('[data-testid=modell-oben]')", 30)
        assert _p(mappe)["einstellungen"]["up_axis"] == wahl
        knopf = "document.querySelector('[data-testid=modell-oben-oeffnen]')?.textContent ?? null"
        assert tab.werte(knopf) == (None if wahl == "Y" else "Angegeben: Z oben …")


def test_hat_inzwischen_ein_anderes_fenster_gewaehlt_gilt_dessen_wahl(browser, lage, umwandler):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    _ersetze(adresse, IFC, NEU)
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben]')", 30)
        assert _setze(adresse, ordner=str(mappe), einstellungen={"up_axis": "Z"})[0] == 200
        tab.klicke("[data-testid=modell-oben-Y]")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben-fehler]')", 30)
        satz = tab.werte("document.querySelector('[data-testid=modell-oben-fehler]').textContent")
    assert satz == ("Inzwischen an anderer Stelle geändert: was oben ist (jetzt «Z»). Deine Angabe ist noch "
                    "nicht übernommen. Lade die Knotenansicht neu.")
    assert _p(mappe)["einstellungen"]["up_axis"] == "Z"


# ---------------------------------------------------------------------------- Satz 3

def test_die_mappe_ist_vermerkt_bevor_die_antwort_hinausgeht(lage, haeuser, server_modul, monkeypatch):
    """Seit A1471 geht jede Antwort erst nach der Reihe hinaus, also nach dem Vermerken. Diese Probe hält
    das fest: mit einer Pause nach dem Senden und mit der einfachen Anfrage, denn ``_oeffne`` in A1423
    fragt ein zweites Mal und wartete das Vermerken ohnehin ab."""
    klasse = server_modul.Flaeche
    echt = klasse._sende

    def mit_pause(self, *a, **k):
        echt(self, *a, **k)
        if self.path.startswith("/api/projekt"):
            self.wfile.flush()
            time.sleep(0.1)

    def einfach(adresse, mappe):
        code, d = _ruf(adresse, "api/projekt?ordner=" + urllib.parse.quote(str(mappe)))
        assert code == 200, d

    monkeypatch.setattr(klasse, "_sende", mit_pause)
    monkeypatch.setattr(a1423, "_oeffne", einfach)
    a1423.test_von_zwei_mappen_gleichen_namens_ist_die_der_ansicht_gemeint(lage, haeuser)


# ---------------------------------------------------------------------------- Runde 2, zweite Lesung

def test_dieselbe_datei_noch_einmal_laesst_die_wahl_stehen(lage, umwandler):
    """M1: Die Wahl galt genau dieser Datei. Wer sie noch einmal lädt, wird nichts gefragt."""
    adresse, mappe, _ = lage
    umwandler()
    _ersetze(adresse, IFC, NEU)
    assert _setze(adresse, ordner=str(mappe), einstellungen={"up_axis": "Z"})[0] == 200
    vorher = _p(mappe)
    _ersetze(adresse, IFC, NEU)
    p = _p(mappe)
    assert p["einstellungen"]["up_axis"] == "Z"
    assert "hochachse_vorher" not in p["import"]
    assert projekt.modellfassung(p) == projekt.modellfassung(vorher) + 1
    assert not _ruf(adresse, "knoten/mappe")[1]["oben"].get("frage")
    # Eine geänderte Datei ist wieder eine neue (Satz 1).
    _ersetze(adresse, IFC + b"\n", NEU)
    assert "up_axis" not in _p(mappe)["einstellungen"]
    assert _ruf(adresse, "knoten/mappe")[1]["oben"]["frage"] is True


def test_dieselbe_datei_noch_einmal_laesst_auch_die_offene_frage_stehen(lage, umwandler):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    _ersetze(adresse, IFC, NEU)
    frage = _ruf(adresse, "knoten/mappe")[1]["oben"]
    assert frage["frage"] is True
    _ersetze(adresse, IFC, NEU)
    assert _ruf(adresse, "knoten/mappe")[1]["oben"] == frage


@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_eine_unlesbare_datei_nimmt_die_offene_frage_nicht_weg(browser, lage, umwandler, tmp_path, groesse):
    """M2: Der Knoten sagt, was nicht lesbar war, und fragt weiter. Der Dialog deckt den Fehler nicht zu."""
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    _ersetze(adresse, IFC, NEU)
    kaputt = tmp_path / "kaputt.glb"
    kaputt.write_bytes(b"kein Modell")
    with _knotenansicht(browser, adresse, groesse) as tab:
        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben]')", 30)
        tab.rufe("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
        tab.warte_auf("!document.querySelector('[data-testid=modell-oben]')", 30)
        _waehle_datei(tab, kaputt)
        tab.warte_auf("!!document.querySelector('[data-testid=modell-noch]')", 30)
        assert tab.werte("document.querySelector('[data-testid=modell-oben-oeffnen]')?.textContent") == "Was ist oben? …"
        assert tab.werte("!document.querySelector('[data-testid=modell-oben]')")
        assert "keine glb" in tab.werte("document.querySelector('[data-testid=modell-satz]').textContent")
        tab.bild(tmp_path / "noch.png")
        assert json.loads(tab.werte("""JSON.stringify((() => {
          const k = document.querySelector('[data-testid=modell-laden]'), r = k.parentElement.getBoundingClientRect();
          return [...k.children].filter((e) => !e.hidden && e.getBoundingClientRect().bottom > r.bottom + 1)
            .map((e) => e.dataset.testid ?? e.className); })())""")) == []
        tab.klicke("[data-testid=modell-oben-oeffnen]")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben-Z]')", 30)
        tab.klicke("[data-testid=modell-oben-Z]")
        tab.warte_auf("!document.querySelector('[data-testid=modell-oben]')", 30)
    assert _p(mappe)["einstellungen"]["up_axis"] == "Z"


def test_bricht_die_leitung_nach_dem_speichern_ab_sagt_der_dialog_dass_gespeichert_ist(browser, lage, umwandler):
    adresse, mappe, _ = lage
    umwandler()
    _stelle(mappe, "Z")
    _ersetze(adresse, IFC, NEU)
    with _knotenansicht(browser, adresse, FENSTER[0]) as tab:
        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben]')", 30)
        tab.werte("(() => { const f = window.fetch; window.fetch = (u, w) => String(u).startsWith('./mappe?ort') "
                  "? Promise.reject(new TypeError('weg')) : f(u, w); return 1; })()")
        tab.klicke("[data-testid=modell-oben-Z]")
        tab.warte_auf("!!document.querySelector('[data-testid=modell-oben-fehler]')", 30)
        satz = tab.werte("document.querySelector('[data-testid=modell-oben-fehler]').textContent")
    assert satz == "Gespeichert: Z oben. Die Ansicht liess sich danach nicht erneuern. Lade sie neu."
    assert _p(mappe)["einstellungen"]["up_axis"] == "Z"
