"""A1198 «Oben ist vorgeschlagen»: die Seite schlägt vor dem ersten Rechnen vor, was oben ist.

Befund (Bestand M14, W06): ``hochachse.py`` misst am Gelände, welche Achse oben ist, aber kein
Weg rief es. Wer ein fremdes Modell öffnete, musste «Y» oder «Z» in ein Feld namens ``up_axis``
tippen und las dazu Entwicklersätze.

Gefahren in Chromium ohne Kopf gegen den echten ``server.py`` und die echte Kette; nur die
Rechenschritte selbst (Blender, Bildmodell) sind die Attrappen der Werkbank. Die Geometrie ist
synthetisch und kommt aus A1197 (Regel 3), der DevTools-Teil aus A0851.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from aiimaging import arbeitsgang, einlass, glbbox, hochachse, kette, projekt
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401 (Vorrichtung)
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe, _z_oben
from test_a1291_varianten import FENSTER, _bis_zum_ende, _starte, _Werk, browser  # noqa: F401

#: Haus und Gelände, je mit der Achse, die wirklich oben ist.
SZENEN = {"Y": SZENE_Y_OBEN, "Z": _z_oben(SZENE_Y_OBEN)}
WUERFEL = (("Haus", (0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),)
ANDERE = {"Y": "Z", "Z": "Y"}

#: Was ein Architekt nicht lesen soll. ``None`` mit Wortgrenze, sonst träfe es fremde Wörter.
ENTWICKLERWORT = re.compile(r"up_axis|bbox|\bNone\b|Up-Achse|Phase-0|accessor", re.I)


class _WerkMitAchse(_Werk):
    """Die Werkbank, die festhält, mit welcher Achse die Kette wirklich rechnet."""

    def __init__(self):
        super().__init__({})
        self.achsen = []

    def geometrie(self, *, knoten, eingaben, out_dir):
        self.achsen.append(knoten.params["up_axis"])
        return super().geometrie(knoten=knoten, eingaben=eingaben, out_dir=out_dir)


@pytest.fixture
def werk(monkeypatch):
    w = _WerkMitAchse()
    for art, schritt in w.tabelle().items():
        monkeypatch.setitem(kette.AUSFUEHRER, art, schritt)
    monkeypatch.setattr(kette, "render_ausfuehrer", lambda **_k: w.render)
    return w


def _mappe(ort: Path, szene, **einstellungen) -> Path:
    arbeitsgang.lege_an(ort / "Haus A", _schreibe(ort / "haus.glb", szene), einstellungen={
        "prompt": "Abendlicht", "seed": 7, **einstellungen})
    return ort / "Haus A"


def _gespeichert(mappe) -> dict:
    return projekt.oeffne(mappe)["projekt"]


_LESE = """(() => {
  const b = document.getElementById('oben');
  const da = !!b && b.getClientRects().length > 0;
  return {da, satz: da ? b.innerText : '',
          knoepfe: da ? [...b.querySelectorAll('button')].map((k) => k.textContent) : [],
          modell: document.getElementById('modell').innerText,
          stand: document.getElementById('stand').textContent,
          rissgrund: document.getElementById('rissgrund').textContent,
          riss: !document.getElementById('rissblock').hidden,
          quer: document.documentElement.scrollWidth - window.innerWidth,
          ueberstand: da && b.scrollWidth > b.clientWidth + 1,
          imFenster: da && b.getBoundingClientRect().bottom <= window.innerHeight};
})()"""

#: Alles, was zu lesen ist: Text, dazu Platzhalter, Kurzhinweise und Ansagen für Vorleser.
_SICHTBAR = """(() => {
  document.querySelectorAll('.felder').forEach((f) => { f.hidden = false; });
  const teile = [document.body.innerText];
  for (const e of document.querySelectorAll('*')) {
    for (const a of ['placeholder', 'title', 'aria-label', 'alt']) {
      if (e.getAttribute(a)) teile.push(e.getAttribute(a));
    }
    if (e.tagName === 'INPUT') teile.push(e.value);
  }
  return teile.join('\\n');
})()"""


def _keine_entwicklerworte(tab) -> None:
    text = tab.werte(_SICHTBAR)
    treffer = [z for z in text.splitlines() if ENTWICKLERWORT.search(z)]
    assert "Hochachse" in text and not treffer, treffer


def _druecke(tab, achse: str) -> None:
    """Den Knopf anklicken, der ``achse`` wählt, und warten, bis die Mappe neu dasteht."""
    assert tab.werte(f"!!document.querySelector('#oben button[data-achse=\"{achse}\"]')"), \
        tab.werte(_LESE)
    tab.klicke(f'#oben button[data-achse="{achse}"]')
    tab.warte_auf("/übernommen/.test(document.getElementById('stand').textContent)")


# ---------------------------------------------------------------------------- Satz 1

@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
@pytest.mark.parametrize("achse", ["Y", "Z"])
def test_vor_dem_ersten_rechnen_steht_der_richtige_vorschlag_mit_bestaetigung(
        browser, server_modul, werk, tmp_path, achse, fenster):
    mappe = _mappe(tmp_path, SZENEN[achse])
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        g = tab.werte(_LESE)
        assert g["da"] and f"Vorschlag: {achse} ist oben" in g["satz"], g
        assert g["knoepfe"] == [f"Ja, {achse} ist oben", f"Nein, {ANDERE[achse]} ist oben"], g
        assert g["quer"] <= 0 and not g["ueberstand"] and g["imFenster"], g
        assert not g["riss"], "ohne Wahl gibt es noch keinen Grundriss"
        # Der Vorschlag entscheidet nichts: In der Mappe steht noch keine Achse.
        assert "up_axis" not in _gespeichert(mappe)["einstellungen"]
        assert not _gespeichert(mappe).get("laeufe") and werk.achsen == []

        _druecke(tab, achse)
        assert _gespeichert(mappe)["einstellungen"]["up_axis"] == achse
        g = tab.werte(_LESE)
        assert "Vorschlag" not in g["satz"] and f"{achse} oben (angegeben)" in g["modell"], g
        # Entweder der Grundriss, oder ein Satz, der sagt, warum es für Z keinen gibt.
        assert g["riss"] or (achse == "Z" and "mit Z oben" in g["rissgrund"]), g

        _starte(tab, 1)
        _bis_zum_ende(tab, adresse)
    assert werk.achsen == [achse]


def test_die_hoehen_helfen_beim_entscheiden(browser, server_modul, tmp_path):
    """Die Szene ist 15,5 m hoch gebaut; auf der falschen Achse wäre sie 30 m hoch."""
    with _Flaeche(server_modul, _mappe(tmp_path, SZENEN["Y"])) as a, _Offen(browser, a) as tab:
        assert "Mit Y oben ist das Modell 15.5\u00a0m hoch, mit Z oben 30\u00a0m." in tab.werte(_LESE)["satz"]


def test_wer_dem_vorschlag_widerspricht_bekommt_seine_achse(
        browser, server_modul, werk, tmp_path):
    mappe = _mappe(tmp_path, SZENEN["Y"])
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        _druecke(tab, "Z")
        g = tab.werte(_LESE)
        assert "Gerechnet wird mit Z oben" in g["satz"] and "Y" in g["satz"], g
        _starte(tab, 1)
        _bis_zum_ende(tab, adresse)
    assert werk.achsen == ["Z"]
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == "Z"


# ---------------------------------------------------------------------------- Satz 2

@pytest.mark.parametrize("fenster", FENSTER, ids=lambda f: f"{f[0]}x{f[1]}")
@pytest.mark.parametrize("wahl", ["Y", "Z"])
def test_ein_wuerfel_bekommt_keinen_vorschlag_sondern_die_wahl(
        browser, server_modul, tmp_path, wahl, fenster):
    mappe = _mappe(tmp_path, WUERFEL)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *fenster) as tab:
        g = tab.werte(_LESE)
        assert g["da"] and "nicht messen" in g["satz"] and "Vorschlag" not in g["satz"], g
        assert g["knoepfe"] == ["Y ist oben", "Z ist oben"], g
        assert g["quer"] <= 0 and not g["ueberstand"] and g["imFenster"], g
        _druecke(tab, wahl)
        assert _gespeichert(mappe)["einstellungen"]["up_axis"] == wahl
        # Ohne Messung bleibt der Weg zurück offen: ein Fehlgriff ist ein Klick.
        assert tab.werte(_LESE)["knoepfe"] == [f"Zu {ANDERE[wahl]} oben wechseln"]


@pytest.mark.parametrize("grund", [
    hochachse.KEINE_KNOTEN, hochachse.OHNE_GRENZEN, hochachse.KEINE_AUSDEHNUNG,
    hochachse.KEIN_GELAENDE, hochachse.MEHRDEUTIG, hochachse.AUSSERHALB_DES_VERTRAGS,
    "ein Grund von morgen"])
def test_jeder_grund_der_messung_hat_einen_lesbaren_satz(server_modul, monkeypatch, grund):
    monkeypatch.setattr(hochachse, "hochachse_aus_geometrie", lambda _p: {
        "achse": None, "grund": grund, "satz": "NICHT ENTSCHEIDBAR: min/max None"})
    o = server_modul.oben("haus.glb", {}, {})
    assert o["achse"] is None and o["vorschlag"] is None
    assert "nicht messen" in o["satz"] and not ENTWICKLERWORT.search(o["satz"]), o
    assert "NICHT ENTSCHEIDBAR" not in o["satz"] and "morgen" not in o["satz"], o


def test_eine_unlesbare_datei_wirft_nicht(server_modul, tmp_path):
    kaputt = tmp_path / "kaputt.glb"
    kaputt.write_bytes(b"glTF und dann nichts")
    for pfad in (kaputt, tmp_path / "fehlt.glb"):
        with pytest.raises((glbbox.GlbError, OSError)):
            hochachse.hochachse_aus_geometrie(pfad)
        o = server_modul.oben(str(pfad), {}, {})
        assert o["vorschlag"] is None and "nicht messen" in o["satz"], o
        assert str(tmp_path) not in o["satz"], "kein Plattenpfad im Satz"


# ---------------------------------------------------------------------------- Satz 3

@pytest.mark.parametrize("fall", ["Vorschlag Y", "Vorschlag Z", "nicht messbar"])
def test_kein_entwicklerwort_auf_der_seite_vor_und_nach_der_wahl(
        browser, server_modul, werk, tmp_path, fall):
    mappe = _mappe(tmp_path, SZENEN.get(fall[-1], WUERFEL))
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        _keine_entwicklerworte(tab)
        # Rechnen ohne Wahl: ein Satz, kein Lauf.
        _starte(tab, 1)
        tab.warte_auf("/oben/.test(document.getElementById('stand').textContent)")
        _keine_entwicklerworte(tab)
        assert werk.achsen == [] and not _gespeichert(mappe).get("laeufe")
        _druecke(tab, "Z")
        _keine_entwicklerworte(tab)
        assert tab.werte("document.getElementById('oben').innerText").strip()


def test_der_exportweg_beim_laden_nennt_oben_und_kein_feld(server_modul):
    """Wird eine Datei abgewiesen, liest man den Weg aus Rhino; er nannte das Feld beim Namen."""
    stand = {"begonnen": 0.0, "stand": "fehler", "satz": einlass.exportweg_fuer_endung(".3dm")}
    satz = server_modul.modell_laden_sicht(stand)["laden"]["satz"]
    assert "Rhino" in satz and "Z oben" in satz and not ENTWICKLERWORT.search(satz), satz


# ---------------------------------------------------------------------------- Satz 4 (bleibt)

@pytest.mark.parametrize("angegeben", ["Y", "Z", "z"])
def test_ohne_bestaetigung_rechnet_die_visbox_mit_der_angegebenen_achse(
        browser, server_modul, werk, tmp_path, angegeben):
    """Angegeben ist das Gegenteil der Messung, oder sie stimmt: gerechnet wird die Angabe."""
    mappe = _mappe(tmp_path, SZENEN["Y"], up_axis=angegeben)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        _starte(tab, 1)
        _bis_zum_ende(tab, adresse)
    assert werk.achsen == [angegeben.upper()]
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == angegeben


def test_widerspricht_die_messung_der_angabe_steht_beides_da(browser, server_modul, tmp_path):
    mappe = _mappe(tmp_path, SZENEN["Y"], up_axis="Z")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        g = tab.werte(_LESE)
        assert "Gerechnet wird mit Z oben, wie angegeben." in g["satz"], g
        assert "Gemessen am Gelände ist aber Y oben." in g["satz"], g
        assert g["knoepfe"] == ["Zu Y oben wechseln"], g
        _keine_entwicklerworte(tab)
        _druecke(tab, "Y")
        g = tab.werte(_LESE)
        assert g["knoepfe"] == [] and "Die Messung am Gelände sagt dasselbe." in g["satz"], g


def test_steht_die_achse_fest_wird_nichts_vorgeschlagen(server_modul, monkeypatch):
    """Aus einer IFC steht die Achse in der Datei: nichts zu messen, nichts zu fragen."""
    monkeypatch.setattr(hochachse, "hochachse_aus_geometrie",
                        lambda _p: pytest.fail("hier gibt es nichts zu messen"))
    fest = {"hochachse": "Y", "hochachse_steht_fest": True}
    assert server_modul.oben("haus.glb", fest, {}) is None
    assert server_modul.oben(None, {}, {}) is None


def test_die_uebrigen_einstellungen_lassen_die_achse_stehen(browser, server_modul, tmp_path):
    """Die Auswahl der Achse ist ein Feld wie die anderen (A1338): ungeändert bleibt sie stehen."""
    mappe = _mappe(tmp_path, SZENEN["Z"], up_axis="Z")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte("document.querySelector('[data-name=\"prompt\"]').value = 'Morgenlicht'")
        tab.werte("uebernehmen()")
        tab.warte_auf("/übernommen/.test(document.getElementById('stand').textContent)")
        e = _gespeichert(mappe)["einstellungen"]
        assert (e["up_axis"], e["prompt"]) == ("Z", "Morgenlicht"), e
        # Und sie lässt sich dort auch ändern.
        tab.werte("document.querySelector('[data-name=\"up_axis\"]').value = 'Y'")
        tab.werte("uebernehmen()")
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == "Y"


@pytest.mark.parametrize("angabe", [{}, {"up_axis": "Zeichnung"}], ids=["keine", "unbrauchbar"])
@pytest.mark.parametrize("weg", ["/api/rechne", "/api/rechne-skizze"])
def test_ohne_achse_startet_kein_weg_einen_lauf(server_modul, werk, tmp_path, weg, angabe):
    mappe = _mappe(tmp_path, SZENEN["Y"], **angabe)
    with _Flaeche(server_modul, mappe) as adresse:
        anfrage = urllib.request.Request(
            adresse.rstrip("/") + weg, headers={"Content-Type": "application/json"},
            data=json.dumps({"ordner": str(mappe), "skizze": "skizze-a.png"}
                            if "skizze" in weg else {"ordner": str(mappe)}).encode())
        with pytest.raises(urllib.error.HTTPError) as f:
            urllib.request.urlopen(anfrage, timeout=20)
        satz = json.loads(f.value.read())["fehler"]
    assert f.value.code == 400 and "oben" in satz and not ENTWICKLERWORT.search(satz), satz
    assert werk.achsen == []


# ---------------------------------------------------------------------------- Runde 2

def _uebernimm(tab, name: str, wert: str) -> str:
    """Ein Feld setzen und den echten Knopf drücken; gibt den Satz beim Knopf zurück."""
    tab.werte("""(() => { const e = document.querySelector('.felder [data-name="%s"]'), k =
        [...document.querySelectorAll('#baum button')].find((b) => /übernehmen/.test(b.textContent));
        e.closest('.felder').hidden = false; e.value = %s; k.id = 'probeknopf';
        k.scrollIntoView({block: 'center'}); })()""" % (name, json.dumps(wert)))
    tab.klicke("#probeknopf")
    tab.warte_auf("/\\.$/.test(document.getElementById('uebernahmestand').textContent)")
    return tab.werte("document.getElementById('uebernahmestand').textContent")


@pytest.mark.parametrize("szene", ["Vorschlag", "Würfel"])
def test_der_prompt_laesst_sich_vor_der_achse_speichern(
        browser, server_modul, werk, tmp_path, szene):
    """Der naheliegende erste Handgriff: Prompt tippen, übernehmen, noch keine Achse gewählt."""
    mappe = _mappe(tmp_path, SZENEN["Z"] if szene == "Vorschlag" else WUERFEL)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        assert _uebernimm(tab, "prompt", "Morgenlicht") == "Einstellungen übernommen."
        e = _gespeichert(mappe)["einstellungen"]
        assert e["prompt"] == "Morgenlicht" and "up_axis" not in e, e
        _keine_entwicklerworte(tab)
        assert tab.werte(_LESE)["knoepfe"], "die Wahl steht noch offen"
        _starte(tab, 1)
        tab.warte_auf("/oben/.test(document.getElementById('stand').textContent)")
    assert werk.achsen == []


@pytest.mark.parametrize("angabe", ["Zeichnung", "Yes"])
@pytest.mark.parametrize("szene", ["Vorschlag", "Würfel"])
def test_eine_angabe_die_niemand_deutet_wird_nie_still_zu_einer_achse(
        browser, server_modul, werk, tmp_path, angabe, szene):
    mappe = _mappe(tmp_path, SZENEN["Y"] if szene == "Vorschlag" else WUERFEL, up_axis=angabe)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        auswahl = "document.querySelector('.felder [data-name=\"up_axis\"]').value"
        assert tab.werte(auswahl) == ""
        assert _uebernimm(tab, "prompt", "Morgenlicht") == "Einstellungen übernommen."
        e = _gespeichert(mappe)["einstellungen"]
        assert (e["prompt"], e["up_axis"]) == ("Morgenlicht", angabe), e
        _starte(tab, 1)
        tab.warte_auf("/oben/.test(document.getElementById('stand').textContent)")
        assert werk.achsen == []
        _druecke(tab, "Z")                              # erst der Mensch wählt
        assert tab.werte(auswahl) == "Z"
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == "Z"


def test_eine_andere_schreibweise_bleibt_beim_uebernehmen_stehen(browser, server_modul, tmp_path):
    mappe = _mappe(tmp_path, SZENEN["Z"], up_axis="Z-up")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        assert tab.werte("document.querySelector('.felder [data-name=\"up_axis\"]').value") == "Z"
        _uebernimm(tab, "prompt", "Morgenlicht")
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == "Z-up"


def test_zwei_fenster_waehlen_verschieden(browser, server_modul, tmp_path):
    mappe = _mappe(tmp_path, SZENEN["Y"])
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b, \
            _Offen(browser, adresse) as a:
        _druecke(a, "Y")
        b.klicke('#oben button[data-achse="Z"]')
        b.warte_auf("/Inzwischen/.test(document.getElementById('stand').textContent)")
        satz = b.werte("document.getElementById('stand').textContent")
        assert "was oben ist (jetzt «Y»)" in satz, satz
        _keine_entwicklerworte(b)
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == "Y"


def test_eine_unlesbare_achse_kann_die_seite_nicht_schicken_und_der_dienst_speichert_sie_nicht(
        browser, server_modul, tmp_path):
    """Die Auswahl kennt nur leer, Y und Z. Wer an der Seite vorbei etwas anderes schickt, wird
    abgewiesen; der Wortlaut dieser Absage gehört der Schnittstelle (``test_s11_hochachse_skizze.py``)."""
    mappe = _mappe(tmp_path, SZENEN["Y"])
    with _Flaeche(server_modul, mappe) as adresse:
        with _Offen(browser, adresse, 1024, 640) as tab:
            assert tab.werte("""[...document.querySelector('select[data-name="up_axis"]').options]
                                .map(o => o.value).join('|')""") == "|Y|Z"
        anfrage = urllib.request.Request(
            adresse + "api/einstellungen", headers={"Content-Type": "application/json"},
            data=json.dumps({"einstellungen": {"up_axis": "Zeichnung"}}).encode())
        with pytest.raises(urllib.error.HTTPError) as f:
            urllib.request.urlopen(anfrage, timeout=20)
        assert f.value.code == 400
    assert "up_axis" not in _gespeichert(mappe)["einstellungen"]


def test_die_auswahl_ist_ein_feld_wie_die_anderen(browser, server_modul, tmp_path):
    """Gewählt und nicht übernommen: Sie übersteht ein Neuladen und lässt sich verwerfen (A1353)."""
    mappe = _mappe(tmp_path, SZENEN["Z"], up_axis="Y")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        auswahl = "document.querySelector('.felder [data-name=\"up_axis\"]')"
        tab.werte(f"(() => {{ const e = {auswahl}; e.closest('.felder').hidden = false;"
                  " e.focus(); e.value = 'Z'; e.dispatchEvent(new Event('input')); })()")
        tab.werte("laden()")
        tab.warte_auf("!/lädt/.test(document.getElementById('stand').textContent)")
        assert tab.werte(auswahl + ".value") == "Z"
        tab.werte("(() => { const k = [...document.querySelectorAll('#baum button')]"
                  ".find((b) => /verwerfen/.test(b.textContent)); k.id = 'verwerfen';"
                  " k.scrollIntoView({block: 'center'}); })()")
        tab.klicke("#verwerfen")
        assert tab.werte(auswahl + ".value") == "Y"
    assert _gespeichert(mappe)["einstellungen"]["up_axis"] == "Y"
