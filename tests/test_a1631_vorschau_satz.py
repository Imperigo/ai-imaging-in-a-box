"""A1631 «Vorschau sagt, warum sie ruht»: der Schalter ist sichtbar gesperrt, und kein Satz trägt interne Notizen.

Die Tiefenarbeit T07 klickte am Render-Knoten «Vorschau» an und las eine Auftragsnummer, ein Datum und einen
internen Entscheid. Gesucht wird hier im ausgelieferten Bau der Knotenansicht: Dort sind die Kommentare weg, und
was übrig bleibt, kann auf dem Schirm stehen. Die Browser-Proben laufen am echten ``server.py``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from aiimaging import knotenweg, kosmo_szene
from test_a0851_klick_zum_bild import browser, server_modul  # noqa: F401 (Vorrichtungen)
from test_a1284_lot_browser import _Knoten, _Ollama
from test_ebenen_e124 import _lauf, _szene

WURZEL = Path(__file__).resolve().parents[1]
DIST = WURZEL / "kosmovis" / "apps" / "visbox-knoten" / "dist"
VIS_TS = WURZEL / "kosmovis" / "packages" / "kosmo-kernel" / "src" / "commands" / "vis.ts"

#: Auftragsnummern (A0051b, auf-20261021-298, ROADMAP 1632), Entscheide mit Nummer oder Datum (O-20261222-04),
#: Tiefenarbeiten (T07), das Wort «Owner».
INTERN = re.compile(r"\bA\d{4}[a-z]?\b|\bauf-(?:orbit-)?\d{8}|\bROADMAP\b|\bEntscheid\w* +E?\d+|\(E\d{2,3}\)|Owner"
                    r"|\bO-\d{8}|\bT\d{2}\b"
                    r"|\b\d{1,2}\.\d{1,2}\.20\d\d\b")

#: Was im Bau steht, aber nicht auf dem Schirm, oder bewusst bleibt. Der Text muss unmittelbar um den Fund stehen.
AUSNAHMEN = {
    # Belege in Tabellen, die kein Satz ausgibt (Kern, Fremdnaht); die Fremdnaht nennt nur den Messtag.
    "Beleg in einer Tabelle": r'(?:beleg|gemessenAm):"[^"]*$',
    # Vertragsfehler für Entwickler und die Konsole des Browsers.
    "Vertrag": r'message:\s*["\'`][^}\n]{0,300}$',
    "Konsole": r"console\.warn\(`[^\n]{0,250}$",
    # Ein Muster, das der Kern in Ergebnissen sucht: wortgleich mit ``kosmo_szene.SATZ_FREIES_BILD``.
    "Suchmuster": r'="FREIES BILD \($',
    # Regel für Lot und Claude, kein Text auf dem Schirm; ``test_mac_katalog_0367`` hält sie wörtlich fest.
    "Werkzeugbeschreibung": r"Ausnahme: Bild aus Skizze mit Qwen-Image, $",
    # Beispiel für ein Datum in einem Eingabefeld.
    "Datumsbeispiel": r"ist kein Datum \(z\. B\. $",
}


def _funde(text: str) -> list[tuple[str, str]]:
    funde = []
    for m in INTERN.finditer(text):
        davor = text[max(0, m.start() - 600):m.start()]
        if not any(re.search(muster, davor) for muster in AUSNAHMEN.values()):
            funde.append((m.group(0), text[max(0, m.start() - 90):m.end() + 40]))
    return funde


def _bau() -> dict[str, str]:
    dateien = [*sorted((DIST / "assets").glob("*.js")), DIST / "ki-werkzeugliste.json"]
    return {d.name: d.read_text(encoding="utf-8") for d in dateien}


# ------------------------------------------------------------------------------------- Satz 2: im ganzen Bau

def test_im_ausgelieferten_bau_steht_keine_interne_notiz_in_einem_satz():
    funde = [(name, *f) for name, text in _bau().items() for f in _funde(text)]
    assert not funde, "\n".join(map(str, funde))


@pytest.mark.parametrize("satz", [
    "Keine Vorschau: gesperrt bis Messung. Seit A0051b startet die Vorschau", "(Owner-Entscheid «Immer vom Render»",
    "gemessen 17.09.2026", "ist gemessen (auf-20261021-298)", "bleibt beim Architekten (E158).",
    "ein weiterer Versuch (O-20261222-04)", "gefunden in der Tiefenarbeit T07"])
def test_die_suche_findet_die_alten_saetze(satz):
    assert _funde(f'x="{satz}"')


# ----------------------------------------------------------------------------------- Satz 1 und 3: die Sätze

def _absage() -> str:
    return re.search(r"export const VORSCHAU_ABSAGE =\s*'([^']+)'", VIS_TS.read_text(encoding="utf-8")).group(1)


def test_der_satz_sagt_warum_und_was_stattdessen_geht():
    satz = _absage()
    assert "gesperrt" in satz and "noch nicht gemessen" in satz and "«Voll» wählen" in satz
    assert len(satz) < 220, "kurz bleiben: der alte Satz hatte über 400 Zeichen"
    assert not re.search(r"Beauty|Render|Backbone|Bridge|Turbo", satz), satz
    assert any(satz in text for text in _bau().values()), "der Bau trägt einen anderen Satz"


def test_kein_preset_mit_default_und_samples_mehr():
    for name, text in _bau().items():
        assert "Default 128" not in text and "kein Preset" not in text, name


# ------------------------------------------- Runde 2: die Sätze zu den Bildwünschen sagen, was der Code heute tut

def _wuensche() -> dict[str, tuple[str, str]]:
    """Zeile → (Wunsch, Grund), aus der Quelle; jeder Satz muss auch im ausgelieferten Bau stehen."""
    quelle = (WURZEL / "kosmovis/apps/kosmo-orbit/src/modules/vis/vis-jobs.ts").read_text(encoding="utf-8")
    liste = quelle.split("export const BILDWEG_OFFEN", 1)[1].split("\n];", 1)[0]
    funde = re.findall(r"zeile: '(\w+)',\s*was: '([^']+)',\s*warum:\s*'([^']+)'", liste)
    assert all(any(satz in bau for bau in _bau().values()) for _, was, warum in funde for satz in (was, warum))
    return {zeile: (was, warum) for zeile, was, warum in funde}


def test_die_ebenen_sind_bestellbar_und_stehen_darum_nicht_unter_den_offenen_wuenschen(tmp_path):
    """Die Bestellung mit ``render.passes`` «alle» wird angenommen, und jede Ebene kommt je Kamera als Datei zurück.
    Dass «Grundlage rendern» genau das bestellt, prüft ``a1631-bildwuensche.test.ts``."""
    gelesen = kosmo_szene.lies_szene(_szene("alle"))
    assert not gelesen["maengel"] and set(gelesen["ebenen"]) == {"schoenbild", "tiefe", "material-id"}
    ordner, ergebnis = _lauf(tmp_path, "alle")
    da = {(e["kamera"], e["art"]) for e in ergebnis["ebenen"] if (ordner / e["datei"]).is_file()}
    assert da == {(k, a) for k in ("Eingang", "Uebersicht") for a in kosmo_szene.EBENEN_ARTEN}
    assert list(_wuensche()) == ["53", "57", "58", "59"]
    assert not any("Ebene" in was for was, _ in _wuensche().values())


def test_jeder_offene_bildwunsch_ist_wirklich_offen():
    wuensche = _wuensche()
    # 53: Referenzbilder weist die Bildseite ab.
    szene = _szene()
    szene["style"]["refs"] = ["stil.png"]
    assert any("style.refs" in m and "abgewiesen" in m for m in kosmo_szene.lies_szene(szene)["maengel"])
    assert "weist Referenzbilder ab" in wuensche["53"][1]
    # 57, 58: Für eine Stelle oder einen Bereich kennt die Bestellung kein Feld, ein fremdes wird abgewiesen.
    for feld in ("maske", "bereich", "inpaint"):
        szene = _szene()
        szene["vis"] = {feld: "x.png"}
        assert any(feld in m for m in kosmo_szene.lies_szene(szene)["maengel"]), feld
    # 58: Von sich aus hält sie die Umgebung des Hauses fest, bei Varianten und an diesem einen Modell.
    assert kosmo_szene.VARIANTEN_VORGABE["umriss_halten"] == "im_lauf"
    assert kosmo_szene.UMRISS_IM_LAUF_GEMESSEN == ("z-image-turbo",)
    assert "bei Varianten mit Z-Image Turbo nur die Umgebung" in wuensche["58"][1]
    # 57, 58, 59: «hier noch kein Werkzeug». Käme eines dazu, muss der Satz mit.
    vis = WURZEL / "kosmovis"
    werkzeuge = [p.name for muster in ("bereich.ts", "bauteilmaske.ts") for p in vis.glob(f"*/*/src/**/{muster}")]
    assert not werkzeuge
    assert all("hier" in wuensche[z][1] and "noch kein Werkzeug" in wuensche[z][1] for z in ("57", "58", "59"))


# --------------------------------------------------------------------------- an der echten Seite, im Browser

def _graph(guete: str | None) -> dict:
    params = {} if guete is None else {"guete": guete}
    return {"id": "g-alt", "kind": "visgraph", "name": "Bestand", "edges": [],
            "nodes": [{"id": "n-render", "typ": "render", "x": 420, "y": 80, "params": params}]}


@pytest.fixture
def seite(request, browser, server_modul, tmp_path):  # noqa: F811
    with _Ollama(lambda _: {"content": "Bereit."}) as o:
        knoten = _Knoten(browser, server_modul, tmp_path, o.adresse)  # legt die Mappe an, öffnet die Seite noch nicht
        (mappe,) = [p.parent for p in tmp_path.rglob("projekt.json")]
        knotenweg.schreibe_graph(mappe, [_graph(request.param)])
        with knoten as k:
            k.tab.warte_auf("!!document.querySelector('[data-testid=\"render-guete\"]')")
            yield k


_ZEILE = "document.querySelector('[data-testid=\"render-guete\"]')"
#: Was auf der Zeile steht: ohne die Kurzhilfen, die unsichtbar im Baum daneben liegen.
_STEHT = """(() => { const z = %s.cloneNode(true);
  z.querySelectorAll('[aria-describedby]').forEach((b) => b.getAttribute('aria-describedby').split(' ')
    .forEach((i) => { const h = z.querySelector('#' + CSS.escape(i)); if (h) h.remove(); })); return z.textContent; })()""" % _ZEILE
_KNOPF = "document.querySelector('[data-testid=\"render-guete-{}\"]')"


def _guete(k):
    return json.loads(k.graph())["graphen"][0]["knoten"][0]["parameter"].get("guete")


def _druecke(k, welcher: str) -> None:
    """Klickt und verlangt Ruhe: Ein gesperrter Knopf löst keine Fehlermeldung aus (der Kern wiese die Wahl ab).
    Der Knoten kann ausserhalb des Fensters liegen; geprüft wird die Wirkung des Klicks."""
    assert k.tab.werte("""(() => { let laut = 0; const h = () => { laut += 1; };
      window.addEventListener('kosmo-fehlermeldung', h); %s.click();
      window.removeEventListener('kosmo-fehlermeldung', h); return laut; })()""" % _KNOPF.format(welcher)) == 0


@pytest.mark.parametrize("seite", [None], indirect=True)
def test_browser_vorschau_ist_sichtbar_gesperrt_und_nicht_waehlbar(seite):
    k = seite
    assert k.tab.werte(_STEHT) == "Güte: Vorschau gesperrt | Voll"
    lage = k.tab.werte("""(() => {
      const v = %s, w = %s, z = %s, s = getComputedStyle(v);
      return {aus: v.getAttribute('aria-disabled'), zeiger: s.cursor, strich: s.textDecorationLine,
              matter: s.color !== getComputedStyle(w).color, passt: z.scrollWidth <= z.clientWidth,
              hilfe: (v.getAttribute('aria-describedby') || '').split(' ').filter(Boolean)
                .map((i) => (document.getElementById(i) || {}).textContent || '').join(' ')};
    })()""" % (_KNOPF.format("vorschau"), _KNOPF.format("voll"), _ZEILE))
    assert lage == {"aus": "true", "zeiger": "not-allowed", "strich": "none", "matter": True, "passt": True,
                    "hilfe": _absage()}
    _druecke(k, "vorschau")
    assert _guete(k) is None and k.tab.werte(_KNOPF.format("voll") + ".getAttribute('aria-pressed')") == "true"


@pytest.mark.parametrize("seite", ["vorschau"], indirect=True)
def test_browser_eine_alte_mappe_sagt_es_und_ein_klick_auf_voll_genuegt(seite):
    k = seite
    assert k.tab.werte(_STEHT) == "Vorschau gesperrt, bitte Voll wählen"
    assert k.tab.werte(f"{_ZEILE}.scrollWidth <= {_ZEILE}.clientWidth"), "der Satz ist abgeschnitten"
    assert _guete(k) == "vorschau", "still umgestellt"
    _druecke(k, "vorschau")
    assert _guete(k) == "vorschau"
    _druecke(k, "voll")
    k.tab.warte_auf(_STEHT + " === 'Güte: Vorschau gesperrt | Voll'")
    assert _guete(k) == "voll"


@pytest.mark.parametrize("seite", [None], indirect=True)
def test_browser_die_auswahl_heisst_ohne_voreinstellung(seite):
    wahl = "document.querySelector('[data-testid=\"vis-preset-select\"]').textContent"
    assert "ohne Voreinstellung" in seite.tab.werte(wahl)
