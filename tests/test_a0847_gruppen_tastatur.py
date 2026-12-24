"""A0847 «Gruppen per Tastatur»: jede Parametergruppe öffnet und schliesst ohne Maus.

Befund des externen Audits (24.11.2026, Station 3, Klappzeilen): Unter «Was gerechnet würde»
liessen sich die Gruppen der Rechenschritte nur mit der Maus aufklappen. Die Klappzeile war ein
``div`` mit einem Klick-Horcher: kein Tab-Stopp, keine Taste, und ein Hilfsmittel, das vorliest,
wusste weder, dass sie sich öffnen lässt, noch ob sie offen ist.

Seither ist die Klappzeile einer Gruppe mit Feldern ein Knopf (``button``) mit
``aria-expanded`` und ``aria-controls`` auf ihre Felder. Enter und Leertaste schalten sie, wie
jeden Knopf; der Mausklick wirkt wie bisher. Der Fokusring ist 2 px im Petrol der Bedienung.

Gefahren wird die echte Seite in Chromium ohne Fenster, gegen den echten ``server.py`` und eine
synthetische Mappe (Regel 3, Mappe aus A0846), gesteuert über das DevTools-Protokoll (Werkzeug
aus A0851, ohne neue Abhängigkeit, E8). Tasten und Klicks gehen als echte Eingaben durch den
Browser. Gibt es kein Chromium, überspringen die Browser-Proben wie in A0851.

Bildbelege (Satz 3) schreibt ``test_bildbelege`` nur mit ``-o a0847_bilder=<ordner>``.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from test_a0846_verborgen import _mappe
from test_a0851_klick_zum_bild import _Chromium, _chromium, _Flaeche

WURZEL = Path(__file__).resolve().parents[1]
FLAECHE = WURZEL / "oberflaeche"
SEITE = FLAECHE / "seite.html"

#: Petrol der Bedienung auf dunklem Grund (Owner-Entscheide K3 und K8, 24.11.2026).
PETROL = "rgb(87, 182, 194)"

_TASTEN = {"Tab": ("Tab", 9, ""), "Enter": ("Enter", 13, "\r"), " ": ("Space", 32, " ")}

#: Die Gruppen in der Reihenfolge der Seite: Klappzeilen, zu denen Felder gehören.
_GRUPPEN = """[...document.querySelectorAll('#baum .knoten > .zeile')]
    .filter((z) => z.parentElement.querySelector(':scope > .felder'))"""

#: Was gerade den Fokus hat, als kurzer Name.
_FOKUS = """(() => { const a = document.activeElement;
  if (!a || a === document.body) return '';
  if (a.matches('#baum .knoten > .zeile')) return 'gruppe:' + a.querySelector('.art').textContent;
  if (a.id) return '#' + a.id;
  return a.tagName.toLowerCase() + ':' + (a.getAttribute('aria-label') || a.textContent || a.name || '')
    .trim().slice(0, 40); })()"""


# ================================================================= Tasten und Klicks

def taste(tab, name: str, *, umschalt: bool = False) -> None:
    code, nummer, text = _TASTEN[name]
    gemeinsam = dict(key=name, code=code, windowsVirtualKeyCode=nummer,
                     nativeVirtualKeyCode=nummer, modifiers=8 if umschalt else 0)
    tab.rufe("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown",
             **gemeinsam, **({"text": text} if text else {}))
    tab.rufe("Input.dispatchKeyEvent", type="keyUp", **gemeinsam)


def fokus(tab) -> str:
    return tab.werte(_FOKUS)


def tab_folge(tab, hoechstens: int = 400) -> list[str]:
    """Alle Tab-Stopps der Seite vom Anfang bis zum Ende, je einmal."""
    tab.werte("document.activeElement && document.activeElement.blur(); scrollTo(0, 0); true")
    folge: list[str] = []
    for _ in range(hoechstens):
        taste(tab, "Tab")
        jetzt = fokus(tab)
        if not jetzt or (folge and jetzt == folge[0]):
            return folge
        folge.append(jetzt)
    raise AssertionError(f"Tab kommt nicht ans Ende: {folge[-10:]}")


def tab_bis(tab, name: str, hoechstens: int = 400) -> None:
    tab.werte("document.activeElement && document.activeElement.blur(); true")
    for _ in range(hoechstens):
        taste(tab, "Tab")
        if fokus(tab) == name:
            return
    raise AssertionError(f"Tab erreicht {name} nicht")


def lage(tab, nummer: int) -> dict:
    """Zustand der Gruppe ``nummer``: Attribute der Zeile, Sichtbarkeit ihrer Felder."""
    return tab.werte(f"""(() => {{ const z = ({_GRUPPEN})[{nummer}];
      const f = z.parentElement.querySelector(':scope > .felder');
      const r = f.getBoundingClientRect();
      return {{ tag: z.tagName.toLowerCase(), expanded: z.getAttribute('aria-expanded'),
               controls: z.getAttribute('aria-controls'), felder_id: f.id || null,
               hidden: f.hidden, display: getComputedStyle(f).display,
               sichtbar: getComputedStyle(f).display !== 'none' && r.height > 0,
               eingaben: f.querySelectorAll('input, select').length }}; }})()""")


def klicke_gruppe(tab, nummer: int) -> None:
    """Ein echter Mausklick in die Mitte der Klappzeile ``nummer``."""
    x, y = tab.werte(f"""(() => {{ const z = ({_GRUPPEN})[{nummer}];
      z.scrollIntoView({{block: 'center'}}); const r = z.getBoundingClientRect();
      return [r.left + r.width / 2, r.top + r.height / 2]; }})()""")
    for art in ("mouseMoved", "mousePressed", "mouseReleased"):
        tab.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left",
                 clickCount=0 if art == "mouseMoved" else 1)


# ============================================================================ Vorrichtungen

@pytest.fixture(scope="module")
def server_modul():
    sys.path.insert(0, str(FLAECHE))
    try:
        import server as modul
        return modul
    finally:
        sys.path.remove(str(FLAECHE))


@pytest.fixture(scope="module")
def browser():
    programm = _chromium()
    if programm is None:
        pytest.skip("Kein Chromium auf diesem Rechner (CHROMIUM setzen)")
    b = _Chromium(programm)
    try:
        yield b
    finally:
        b.beende()


@pytest.fixture(scope="module")
def mappe(tmp_path_factory):
    return _mappe(tmp_path_factory.mktemp("a0847"), 0)


class _Seite:
    """Die Visbox-Seite mit der synthetischen Mappe in einem eigenen Tab."""

    def __init__(self, browser, server_modul, mappe, breite: int = 1440, hoehe: int = 900):
        self.browser, self.groesse = browser, (breite, hoehe)
        self.flaeche = _Flaeche(server_modul, mappe)

    def __enter__(self):
        adresse = self.flaeche.__enter__()
        self.tab, self.kennung = self.browser.neuer_tab()
        self.tab.fenster(*self.groesse)
        self.tab.gehe(adresse)
        self.tab.warte_auf(f"""(() => {{ const s = document.getElementById('stand');
            return !!s && /Bilder, /.test(s.textContent) && ({_GRUPPEN}).length > 0; }})()""")
        return self.tab

    def __exit__(self, *_a):
        self.browser.schliesse_tab(self.tab, self.kennung)
        self.flaeche.__exit__()


@pytest.fixture()
def seite(browser, server_modul, mappe):
    with _Seite(browser, server_modul, mappe) as tab:
        yield tab


def _arten(tab) -> list[str]:
    return tab.werte(f"({_GRUPPEN}).map((z) => z.querySelector('.art').textContent)")


# ---------------------------------------------------------------------------- Satz 1

def test_jede_gruppenzeile_ist_mit_tab_erreichbar(seite):
    arten = _arten(seite)
    assert len(arten) >= 2, f"zu wenig Gruppen in der Prüfmappe: {arten}"
    folge = tab_folge(seite)
    erreicht = [s.split(":", 1)[1] for s in folge if s.startswith("gruppe:")]
    assert erreicht == arten, f"Tab erreicht {erreicht}, Gruppen sind {arten}"


@pytest.mark.parametrize("name", ["Enter", " "], ids=["Enter", "Leertaste"])
def test_enter_und_leertaste_schalten_die_gruppe(seite, name):
    for nummer, art in enumerate(_arten(seite)):
        tab_bis(seite, "gruppe:" + art)
        vorher = lage(seite, nummer)
        assert vorher["tag"] == "button", vorher
        assert vorher["expanded"] == "false" and not vorher["sichtbar"], (art, vorher)
        assert vorher["controls"] and vorher["controls"] == vorher["felder_id"], (art, vorher)
        taste(seite, name)
        offen = lage(seite, nummer)
        assert offen["expanded"] == "true", (art, name, offen)
        assert offen["sichtbar"] and offen["eingaben"] > 0, (art, name, offen)
        assert fokus(seite) == "gruppe:" + art, "der Fokus bleibt an der Zeile"
        taste(seite, name)
        zu = lage(seite, nummer)
        assert zu["expanded"] == "false" and not zu["sichtbar"], (art, name, zu)


def test_der_name_der_gruppe_steht_im_accessibility_tree(seite):
    seite.rufe("Accessibility.enable")
    knoten = seite.rufe("Accessibility.getFullAXTree")["nodes"]
    knoepfe = []
    for k in knoten:
        if (k.get("role") or {}).get("value") != "button":
            continue
        eigenschaften = {e["name"]: e["value"].get("value") for e in k.get("properties", [])}
        knoepfe.append({"name": (k.get("name") or {}).get("value", ""),
                        "expanded": eigenschaften.get("expanded")})
    for art in _arten(seite):
        treffer = [k for k in knoepfe if k["name"].startswith(art)]
        assert treffer, f"kein Knopf mit dem Namen der Gruppe {art!r}: {knoepfe}"
        assert treffer[0]["expanded"] is False, treffer


def test_der_fokusring_ist_zwei_pixel_petrol(seite):
    art = _arten(seite)[0]
    tab_bis(seite, "gruppe:" + art)
    stil = seite.werte("""(() => { const c = getComputedStyle(document.activeElement);
        return [c.outlineStyle, c.outlineWidth, c.outlineColor]; })()""")
    assert stil == ["solid", "2px", PETROL], stil


def _alle_stimmen(tab) -> list[dict]:
    """Was ein Vorleser je Gruppe sagt, gleich dem, was zu sehen ist."""
    zustand = [lage(tab, i) for i in range(len(_arten(tab)))]
    for z in zustand:
        assert z["expanded"] == ("true" if z["sichtbar"] else "false"), zustand
    return zustand


def _tippe_in_gruppe(tab, nummer: int) -> str:
    """Öffnet die Gruppe und tippt in ihr erstes Textfeld, ohne zu übernehmen. Gibt den Namen des Felds zurück."""
    klicke_gruppe(tab, nummer)
    name = tab.werte(f"""(() => {{ const f = ({_GRUPPEN})[{nummer}].parentElement
        .querySelector(':scope > .felder input:not([type=checkbox])');
      f.focus(); f.value = '7'; f.dispatchEvent(new Event('input', {{bubbles: true}})); return f.dataset.name; }})()""")
    assert name
    return name


def _mit_textfeld(tab) -> list[int]:
    return tab.werte(f"""({_GRUPPEN}).flatMap((z, i) =>
        z.parentElement.querySelector(':scope > .felder input:not([type=checkbox])') ? [i] : [])""")


def _lade_neu(tab, aufruf: str) -> None:
    """Baut die Seite neu; dass sie es tat, sagt die verschwundene alte Zeile."""
    tab.werte(f"window.alteZeile = ({_GRUPPEN})[0]; {aufruf}; true")
    tab.warte_auf(f"!window.alteZeile.isConnected && ({_GRUPPEN}).length > 0")


@pytest.mark.parametrize("aufruf", ["laden()", "laden(undefined, [], true)"], ids=["Oeffnen", "Lauf zu Ende"])
def test_nach_dem_neuladen_sagt_die_zeile_was_zu_sehen_ist(seite, aufruf):
    """Runde 2, Mangel M1: Eine Gruppe mit getipptem Wert blieb offen, ihre Zeile sagte «eingeklappt»."""
    nummer = _mit_textfeld(seite)[-1]
    name = _tippe_in_gruppe(seite, nummer)
    _lade_neu(seite, aufruf)
    zustand = _alle_stimmen(seite)
    assert [i for i, z in enumerate(zustand) if z["sichtbar"]] == [nummer], zustand
    assert seite.werte(f"document.querySelector('.felder [data-name=\"{name}\"]').value") == "7"
    klicke_gruppe(seite, nummer)
    assert not _alle_stimmen(seite)[nummer]["sichtbar"], "ein Klick schliesst sie"


def test_am_ende_eines_laufs_bleibt_offen_was_offen_war(seite):
    """Runde 2, Befund B1: ``ansichtMerken`` (A1444) stellt Gruppen auch ohne getippten Wert wieder her."""
    anzahl = len(_arten(seite))
    for nummer in range(1, anzahl):
        klicke_gruppe(seite, nummer)
    _lade_neu(seite, "laden(undefined, [], true)")
    assert [z["sichtbar"] for z in _alle_stimmen(seite)] == [False] + [True] * (anzahl - 1)


# ---------------------------------------------------------------------------- Satz 2

def test_der_mausklick_klappt_wie_heute(seite):
    for nummer, art in enumerate(_arten(seite)):
        assert not lage(seite, nummer)["sichtbar"], art
        klicke_gruppe(seite, nummer)
        offen = lage(seite, nummer)
        assert offen["sichtbar"] and offen["eingaben"] > 0, (art, offen)
        klicke_gruppe(seite, nummer)
        assert not lage(seite, nummer)["sichtbar"], art


def test_die_tab_folge_vor_und_nach_den_gruppen_bleibt(seite):
    """Die Gruppen kommen als Tab-Stopps an ihrer Stelle dazu, alles andere bleibt in seiner
    Reihenfolge: gleich wie mit Zeilen, die keinen Tab-Stopp haben (Stand vor A0847)."""
    mit = tab_folge(seite)
    seite.werte(f"({_GRUPPEN}).forEach((z) => z.setAttribute('tabindex', '-1')); true")
    ohne = tab_folge(seite)
    seite.werte(f"({_GRUPPEN}).forEach((z) => z.removeAttribute('tabindex')); true")
    assert [s for s in mit if not s.startswith("gruppe:")] == ohne, (mit, ohne)
    stellen = [i for i, s in enumerate(mit) if s.startswith("gruppe:")]
    if stellen:  # auf dem Stand vor A0847 gibt es keine
        assert stellen == list(range(stellen[0], stellen[0] + len(stellen))), (
            "die Gruppen stehen nicht beieinander", mit)


# ---------------------------------------------------------------------------- Satz 3

def _bildordner(request) -> Path | None:
    for eintrag in request.config.getoption("override_ini") or []:
        schluessel, _, wert = eintrag.partition("=")
        if schluessel.strip() == "a0847_bilder" and wert.strip():
            return Path(wert.strip())
    return None


def test_bildbelege(browser, server_modul, mappe, request):
    """Satz 3: Bildbelege mit sichtbarem Fokus in 1024 x 640 und 1440 x 900. Nur der Abschnitt
    «Was gerechnet würde» bleibt stehen; Tab läuft bis in den Abschnitt (Bild «tab»). Liegt der
    Fokus dann auf einer Gruppe, öffnet Enter sie (Bild «offen»). Läuft auch auf dem Stand vor
    A0847. WebP verlustfrei, wenn Pillow da ist, sonst PNG. Nur mit ``-o a0847_bilder=<ordner>``."""
    ziel = _bildordner(request)
    if ziel is None:
        return
    ziel.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - je nach Umgebung
        Image = None

    def ablegen(tab, name: str) -> None:
        roh = ziel / f"{name}.png"
        tab.bild(roh)
        assert roh.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", name
        if Image is not None:
            with Image.open(roh) as bild:
                bild.save(ziel / f"{name}.webp", "WEBP", lossless=True, quality=100, method=6)
            roh.unlink()

    nur_abschnitt = """(() => { const mein = document.getElementById('baum').closest('section');
        for (const s of document.querySelectorAll('body > header, main > section'))
          if (s !== mein) s.style.display = 'none';
        document.activeElement && document.activeElement.blur(); scrollTo(0, 0); return true; })()"""
    im_abschnitt = "!!document.activeElement.closest('section') && " \
                   "document.activeElement.closest('section').contains(document.getElementById('baum'))"
    for breite, hoehe in ((1024, 640), (1440, 900)):
        with _Seite(browser, server_modul, mappe, breite, hoehe) as tab:
            tab.werte(nur_abschnitt)
            for _ in range(80):
                taste(tab, "Tab")
                if tab.werte(im_abschnitt):
                    break
            ablegen(tab, f"gruppen-{breite}x{hoehe}-tab")
            if fokus(tab).startswith("gruppe:"):
                taste(tab, "Enter")
                ablegen(tab, f"gruppen-{breite}x{hoehe}-offen")
