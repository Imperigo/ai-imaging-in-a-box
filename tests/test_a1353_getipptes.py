"""A1353 «Getipptes gilt»: «Rechnen» nimmt den Text, der im Feld steht, und nichts Getipptes oder
Gezeichnetes verschwindet.

Funde F7 und F9 der Suche als frischer Nutzer: Wer einen neuen Prompt tippte und direkt «Rechnen»
drückte, bekam ein Bild zum alten Prompt, und der neue war danach weg. Und wer weiterzeichnete,
während die Skizze abgelegt wurde, verlor die neuen Striche.

Gefahren in Chromium ohne Kopf gegen den echten ``server.py`` und die echte Kette; nur die
Rechenschritte selbst sind die Attrappen der Werkbank. Synthetische Mappen (Regel 3).
"""
from __future__ import annotations

import json

import pytest

from aiimaging import arbeitsgang, projekt
from conftest import _mini_png
from test_a0851_klick_zum_bild import _Flaeche, _Offen, server_modul  # noqa: F401
from test_a1197_z_oben import SZENE_Y_OBEN, _schreibe
from test_a1285_bericht_knopf import _chromium
from test_a1291_varianten import _mappe, werk  # noqa: F401
from test_a1338_einstellungen import _feld, _standpunkt, _steht, _tippe, _uebernimm

FENSTER = ((1024, 640), (1440, 900))
STAND = "document.getElementById('stand').textContent"


@pytest.fixture(scope="module")
def browser():
    with _chromium() as b:
        yield b


@pytest.fixture
def mappe(tmp_path):
    """Ein Haus mit einem Bild und einer wartenden Skizze."""
    ort = tmp_path / "Haus A"
    arbeitsgang.lege_an(ort, _schreibe(tmp_path / "haus.glb", SZENE_Y_OBEN), einstellungen={
        "prompt": "Abendlicht", "seed": 7, "up_axis": "Y"})
    p = projekt.oeffne(ort)["projekt"]
    (ort / "bild_001.png").write_bytes(_mini_png(960, 540))
    projekt.vermerke_bild(p, bild="bild_001.png", schicht="ai-imaging-layer", urteil=True,
                          score=0.95, schwelle=0.8)
    (ort / "skizze_001.png").write_bytes(_mini_png(960, 540))
    projekt.vermerke_skizze(p, skizze="skizze_001.png", ueber="bild_001.png", bemerkung="heller")
    projekt.speichere(p, ort)
    return ort


@pytest.fixture
def prompts(werk):  # noqa: F811
    """Die Prompts, die beim Bildschritt wirklich ankamen."""
    w, angekommen = werk(), []
    echt = w.render

    def render(*, knoten, **rest):
        angekommen.append((knoten.params["prompt"], knoten.params["seed"]))
        return echt(knoten=knoten, **rest)

    w.render = render
    return w, angekommen


def _rechne(tab, knopf: str = "#rechnen") -> str:
    """Der echte Klick; wartet, bis der Lauf zu Ende oder abgesagt ist."""
    tab.werte("window.scrollTo(0, 0)")
    tab.klicke(knopf)
    tab.warte_auf(f"/Lauf|Bild|gerechnet|geändert/.test({STAND})"
                  f" && !/lädt|rechnet …|startet|übernimmt/.test({STAND})", 60)
    return tab.werte(STAND)


def _wert(tab, name: str) -> str:
    return tab.werte(_feld(name) + ".value")


# ---------------------------------------------------------------------------- Satz 1

@pytest.mark.parametrize("groesse", FENSTER, ids=["1024x640", "1440x900"])
def test_rechnen_nimmt_den_getippten_prompt(browser, server_modul, mappe, prompts, groesse):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, *groesse) as tab:
        _tippe(tab, "prompt", "Morgennebel")
        _tippe(tab, "seed", "11")
        tab.werte(f"{STAND.replace('.textContent', '')}.textContent = 'startet'")
        _rechne(tab)
        tab.warte_auf("document.querySelectorAll('#bilder .bild').length === 2", 30)
        assert prompts[1] == [("Morgennebel", 11)]
        assert _steht(mappe)["prompt"] == "Morgennebel"
        assert _wert(tab, "prompt") == "Morgennebel" and _wert(tab, "seed") == "11"


def test_was_sich_nicht_speichern_laesst_startet_keinen_lauf(browser, server_modul, mappe, prompts):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        _tippe(tab, "prompt", "Morgennebel")
        _tippe(tab, "seed", "elf")
        satz = _rechne(tab)
        assert satz.startswith("Nicht gerechnet. ") and "«seed» (elf)" in satz, satz
        assert "Error" not in satz and "fetch" not in satz, "ein Satz, kein Programmtext"
        assert tab.werte("document.getElementById('uebernahmestand').textContent") == satz
        assert _wert(tab, "prompt") == "Morgennebel" and _wert(tab, "seed") == "elf"
        assert _steht(mappe)["prompt"] == "Abendlicht"
        assert not prompts[1] and len(projekt.oeffne(mappe)["projekt"]["bilder"]) == 1


def test_auch_aus_einer_skizze_gelten_die_getippten_einstellungen(
        browser, server_modul, mappe, prompts):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        _tippe(tab, "seed", "elf")
        tab.werte("(() => { const k = document.querySelector('#schlange .knopfzeile button');"
                  " k.id = 'los'; k.scrollIntoView({block: 'center'}); })()")
        tab.klicke("#los")
        tab.warte_auf(f"/^Nicht gerechnet/.test({STAND})")
        assert not prompts[1]


def test_ohne_eingabe_rechnet_es_wie_bisher(browser, server_modul, mappe, prompts):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte("document.getElementById('stand').textContent = 'startet'")
        _rechne(tab)
        assert prompts[1] == [("Abendlicht", 7)]


# ---------------------------------------------------------------------------- Satz 2

_TIPPE_UEBERALL = """(() => {
  const setze = (e, w) => { e.value = w; e.dispatchEvent(new Event('input')); };
  setze(document.querySelector('#schlange .anweisung'), 'mehr Schnee');
  for (const k of document.querySelectorAll('#schlange input[type=checkbox]')) k.checked = true;
  for (const [ort, name] of [['#bilder', 'Ansicht Nord'], ['#schlange', 'Skizze Nord']]) {
    document.querySelector(ort + ' .benennen button').click();
    setze(document.querySelector(ort + ' .benennen input'), name);
  }
})()"""
_LIES_UEBERALL = """[document.querySelector('#schlange .anweisung').value,
  [...document.querySelectorAll('#schlange input[type=checkbox]')].every((k) => k.checked),
  (document.querySelector('#bilder .benennen input') || {}).value || null,
  (document.querySelector('#schlange .benennen input') || {}).value || null]"""
_UEBERALL = ["mehr Schnee", True, "Ansicht Nord", "Skizze Nord"]


@pytest.mark.parametrize("anlass", ["lauf", "standpunkt", "einstellungen"])
def test_getipptes_uebersteht_das_neuladen(browser, server_modul, mappe, prompts, anlass):
    w, _ = prompts
    if anlass == "lauf":
        halt = w.render

        def render(**rest):
            w.erreicht.set()
            assert w.weiter.wait(60)
            return halt(**rest)

        w.render = render
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        felder = tab.werte("[...document.querySelectorAll('.felder input[data-name]')]"
                           ".map((e) => e.dataset.name)")
        assert len(felder) > 20
        if anlass == "lauf":                            # getippt wird, während es rechnet
            tab.werte("window.scrollTo(0, 0)")
            tab.klicke("#rechnen")
            assert w.erreicht.wait(30)
        if anlass == "einstellungen":
            _tippe(tab, "prompt", "Morgennebel")
        else:
            for name in felder:
                _tippe(tab, name, "x " + name)
        tab.werte(_TIPPE_UEBERALL)

        if anlass == "lauf":
            w.weiter.set()
            tab.warte_auf("document.querySelectorAll('#bilder .bild').length === 2", 30)
            tab.warte_auf(f"!/lädt/.test({STAND})")
        elif anlass == "standpunkt":
            assert _standpunkt(tab, 0.2, 0.8).startswith("Standpunkt übernommen")
        else:
            assert _uebernimm(tab) == "Einstellungen übernommen."

        assert tab.werte(_LIES_UEBERALL) == _UEBERALL
        if anlass != "einstellungen":
            stehen = {n: _wert(tab, n) for n in felder}
            if anlass == "standpunkt":
                # Diese zwei hat «Standpunkt übernehmen» eben selbst gesetzt, und das gilt.
                assert json.loads(stehen.pop("auge")) == _steht(mappe)["auge"]
                assert json.loads(stehen.pop("blick_auf")) == _steht(mappe)["blick_auf"]
            assert stehen == {n: "x " + n for n in stehen}


def test_eine_skizze_vom_ipad_nimmt_keine_getippte_anweisung_weg(browser, server_modul, mappe):
    """Alle zehn Sekunden sieht die Seite nach, und die Warteschlange wird neu gezeichnet."""
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte(_TIPPE_UEBERALL)
        p = projekt.oeffne(mappe)["projekt"]
        (mappe / "skizze_002.png").write_bytes(_mini_png(960, 540))
        projekt.vermerke_skizze(p, skizze="skizze_002.png", ueber="bild_001.png")
        projekt.speichere(p, mappe)
        tab.werte("nachsehen()")
        assert tab.werte("[...document.querySelectorAll('#schlange .anweisung')]"
                         ".map((e) => e.value)") == ["", "mehr Schnee"]
        assert tab.werte("document.querySelector('#schlange .benennen input').value") == "Skizze Nord"


def test_wer_gerade_tippt_tippt_nach_dem_lauf_im_selben_feld_weiter(
        browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte(f"(() => {{ const e = {_feld('prompt')}; e.closest('.felder').hidden = false;"
                  " e.focus(); e.setSelectionRange(5, 5); })()")
        tab.rufe("Input.insertText", text=" im Winter")
        tab.werte("laden()")
        tab.rufe("Input.insertText", text=" und")
        assert _wert(tab, "prompt") == "Abend im Winter undlicht"


def test_was_waehrend_des_speicherns_dazukommt_bleibt_stehen(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte(_VERZOEGERT % ("/api/einstellungen", 400))
        _tippe(tab, "prompt", "Morgen")
        tab.werte("(() => { uebernehmen(); })()")
        _tippe(tab, "prompt", "Morgennebel")
        tab.warte_auf(f"/^Einstellungen übernommen/.test({STAND})")
        assert _steht(mappe)["prompt"] == "Morgen" and _wert(tab, "prompt") == "Morgennebel"
        assert _uebernimm(tab) == "Einstellungen übernommen."
        assert _steht(mappe)["prompt"] == "Morgennebel"


def test_eine_andere_mappe_bekommt_nichts_davon(browser, server_modul, mappe, tmp_path):
    andere = _mappe(tmp_path, "Haus B")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        _tippe(tab, "prompt", "Morgennebel")
        tab.werte(f"(async () => {{ document.getElementById('ordner').value = "
                  f"{json.dumps(str(andere))}; await oeffnen(); }})()")
        tab.warte_auf(f"/0 Bilder|Noch|kein/.test({STAND}) || !/lädt/.test({STAND})")
        assert _wert(tab, "prompt") == "Abendlicht"


# ---------------------------------------------------------------------------- Satz 3

#: Die Antwort des echten Servers kommt verspätet an.
_VERZOEGERT = """(() => { const echt = window.fetch; window.fetch = async (weg, ...rest) => {
  const a = await echt(weg, ...rest);
  if (String(weg) === '%s') await new Promise((r) => setTimeout(r, %d));
  return a; }; })()"""

#: Wie viele Punkte der Tafel in der linken und in der rechten Hälfte bemalt sind.
_BEMALT = """(() => { const c = document.getElementById('tafel'), h = c.width / 2;
  const z = (x) => c.getContext('2d').getImageData(x, 0, h, c.height).data
    .reduce((n, w, i) => n + (i % 4 === 3 && w > 0 ? 1 : 0), 0);
  return [z(0) > 0, z(h) > 0]; })()"""


def _strich(tab, von: float, bis: float) -> None:
    r = tab.werte("(() => { const r = document.getElementById('tafel').getBoundingClientRect();"
                  " return [r.left, r.top, r.width, r.height]; })()")
    y = r[1] + r[3] / 2
    for art, fx in (("mouseMoved", von), ("mousePressed", von), ("mouseMoved", (von + bis) / 2),
                    ("mouseMoved", bis), ("mouseReleased", bis)):
        tab.rufe("Input.dispatchMouseEvent", type=art, x=r[0] + fx * r[2], y=y, button="left",
                 buttons=1 if art != "mouseReleased" else 0,
                 clickCount=1 if art in ("mousePressed", "mouseReleased") else 0)


@pytest.fixture
def zeichnen(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.warte_auf("document.getElementById('unterlagenbild').naturalWidth > 0"
                      " && document.getElementById('tafel').width === 960")
        tab.werte("document.getElementById('tafel').scrollIntoView({block: 'center'})")
        yield tab


def _skizzen(mappe) -> int:
    return len(projekt.oeffne(mappe)["projekt"]["skizzen"])


@pytest.mark.parametrize("ms", [400, 1200])
def test_ein_strich_waehrend_des_ablegens_bleibt(zeichnen, mappe, ms):
    tab = zeichnen
    tab.werte(_VERZOEGERT % ("/api/skizze", ms))
    _strich(tab, 0.1, 0.4)
    tab.werte("(() => { skizzeAblegen(); })()")
    _strich(tab, 0.6, 0.9)
    assert tab.werte(_BEMALT) == [True, True]
    tab.warte_auf(f"/Bild/.test({STAND}) && !/legt ab|lädt/.test({STAND})")
    assert _skizzen(mappe) == 2
    assert tab.werte(_BEMALT) == [False, True], "der abgelegte ist weg, der neue bleibt"
    tab.werte("(() => { skizzeAblegen(); })()")
    tab.warte_auf(_BEMALT.replace("return [z(0) > 0, z(h) > 0]", "return !z(0) && !z(h)"))
    assert _skizzen(mappe) == 3, "der neue Strich lässt sich ablegen"


def test_zweimal_ablegen_waehrend_die_erste_antwort_fehlt(zeichnen, mappe):
    """Ein zweiter Klick ohne neuen Strich legt nichts doppelt an und nimmt nichts Neues weg."""
    tab = zeichnen
    tab.werte(_VERZOEGERT % ("/api/skizze", 500))
    _strich(tab, 0.1, 0.4)
    tab.werte("(() => { skizzeAblegen(); skizzeAblegen(); })()")
    _strich(tab, 0.6, 0.9)
    tab.werte("new Promise((r) => setTimeout(r, 1500))")
    assert _skizzen(mappe) == 2 and tab.werte(_BEMALT) == [False, True]


def test_ohne_neuen_strich_ist_die_tafel_nach_dem_ablegen_leer(zeichnen, mappe):
    tab = zeichnen
    _strich(tab, 0.1, 0.4)
    tab.werte("(() => { skizzeAblegen(); })()")
    tab.warte_auf(_BEMALT.replace("return [z(0) > 0, z(h) > 0]", "return !z(0) && !z(h)"))
    assert _skizzen(mappe) == 2 and tab.werte("tafel.gezeichnet") is False


# ---------------------------------------------------------------------------- Satz 4

def test_rechnen_ersetzt_nicht_was_ein_anderes_fenster_gesetzt_hat(
        browser, server_modul, mappe, prompts):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b, \
            _Offen(browser, adresse) as a:
        _tippe(a, "prompt", "Morgennebel")
        _uebernimm(a)
        _tippe(b, "prompt", "Schneetreiben")
        satz = _rechne(b)
        assert satz.startswith("Nicht gerechnet. Inzwischen an anderer Stelle geändert")
        assert "«Morgennebel»" in satz and "noch einmal «Rechnen»" in satz
        assert not prompts[1] and _steht(mappe)["prompt"] == "Morgennebel"
        assert _wert(b, "prompt") == "Schneetreiben"
        b.werte("document.getElementById('stand').textContent = 'startet'")
        _rechne(b)
        assert prompts[1] == [("Schneetreiben", 7)], "das zweite Mal ist es gewollt"


def test_auch_nach_einem_neuladen_wird_der_fremde_wert_gemeldet(browser, server_modul, mappe):
    """Das Fenster lädt neu und behält den Text. Vom fremden Wert hat hier noch niemand etwas
    gelesen, also darf das Übernehmen ihn nicht still ersetzen."""
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b, \
            _Offen(browser, adresse) as a:
        _tippe(b, "prompt", "Schneetreiben")
        _tippe(a, "prompt", "Morgennebel")
        _uebernimm(a)
        assert _standpunkt(b, 0.2, 0.8).startswith("Standpunkt übernommen")
        assert _wert(b, "prompt") == "Schneetreiben"
        assert "Inzwischen an anderer Stelle geändert" in _uebernimm(b)
        assert _steht(mappe)["prompt"] == "Morgennebel"


def test_ein_name_aus_einem_anderen_fenster_wird_genannt(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte(_TIPPE_UEBERALL)
        p = projekt.oeffne(mappe)["projekt"]
        p["bilder"][0]["titel"] = "Ansicht Süd"
        projekt.speichere(p, mappe)
        tab.werte("laden()")
        text = tab.werte("document.querySelector('#bilder .benennen').innerText")
        assert "Inzwischen an anderer Stelle in «Ansicht Süd» umbenannt" in text
        assert tab.werte("document.querySelector('#bilder .benennen input').value") == "Ansicht Nord"


# ---------------------------------------------------------------------------- Runde 2: die Befunde der Gegenlesung

_VERWERFEN = "[...document.querySelectorAll('#baum button')].find((b) => /verwerfen/.test(b.textContent))"


def _verwirf(tab) -> None:
    tab.werte(f"(() => {{ const k = {_VERWERFEN}; k.id = 'verwerfen';"
              " k.scrollIntoView({block: 'center'}); })()")
    tab.klicke("#verwerfen")


def test_nach_dem_fremden_wert_laesst_sich_die_eigene_eingabe_verwerfen(
        browser, server_modul, mappe, prompts):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as b, \
            _Offen(browser, adresse) as a:
        assert b.werte(_VERWERFEN + ".hidden"), "ohne Eingabe gibt es nichts zu verwerfen"
        _tippe(b, "prompt", "Schneetreiben")
        _tippe(a, "prompt", "Morgennebel")
        _uebernimm(a)
        assert a.werte(_VERWERFEN + ".hidden"), "gespeichert ist nichts mehr offen"
        satz = _uebernimm(b)
        assert "oder «Rechnen», sonst «Eingaben verwerfen»" in satz, satz
        _verwirf(b)
        assert _wert(b, "prompt") == "Morgennebel" and b.werte(_VERWERFEN + ".hidden")
        b.werte("document.getElementById('stand').textContent = 'startet'")
        _rechne(b)
        assert prompts[1] == [("Morgennebel", 7)] and _steht(mappe)["prompt"] == "Morgennebel"


def test_eine_eingabe_in_einer_zugeklappten_gruppe_ist_zu_sehen(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        name = tab.werte("(() => { const f = document.querySelector('#baum .zeile + .felder');"
                         " return f.querySelector('[data-name]').dataset.name; })()")
        zeile = f"{_feld(name)}.closest('.knoten').querySelector('.zeile')"
        assert "übernommen" not in tab.werte(zeile + ".innerText")
        _tippe(tab, name, "3")
        tab.werte(zeile + ".click()")
        assert tab.werte(_feld(name) + ".closest('.felder').hidden")
        assert "1 Eingabe noch nicht übernommen, gilt beim Rechnen" in tab.werte(zeile + ".innerText")
        assert tab.werte("document.documentElement.scrollWidth - window.innerWidth") <= 0
        _verwirf(tab)
        assert "übernommen" not in tab.werte(zeile + ".innerText")


def test_der_lauf_startet_nicht_in_einer_mappe_die_erst_nach_dem_klick_aufging(
        browser, server_modul, mappe, prompts, tmp_path):
    andere = _mappe(tmp_path, "Haus B")
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte(_VERZOEGERT % ("/api/einstellungen", 700))
        _tippe(tab, "prompt", "Morgennebel")
        tab.werte("window.scrollTo(0, 0)")
        tab.klicke("#rechnen")
        tab.werte(f"(async () => {{ document.getElementById('ordner').value = "
                  f"{json.dumps(str(andere))}; await oeffnen(); }})()")
        tab.warte_auf(f"/andere Mappe offen/.test({STAND})")
        assert not prompts[1] and _steht(mappe)["prompt"] == "Morgennebel"


def test_ist_der_dienst_weg_steht_nicht_da_der_stand_sei_von_heute(browser, server_modul, mappe):
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse) as tab:
        tab.werte("window.fetch = async () => { throw new TypeError('weg'); }")
        satz = _uebernimm(tab)
        assert "heutige Stand" not in satz and "erreicht" in satz, satz
