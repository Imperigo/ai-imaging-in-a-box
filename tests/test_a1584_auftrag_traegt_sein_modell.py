"""A1584 «Auftrag trägt sein Modell»: Name und Modell eines Auftrags stammen aus der Mappe, die ich sehe,
auch wenn der Wechsel in eine neue abbricht oder das Lesen lange dauert. Nennt die Bestellung eine Mappe,
die der Server nicht findet, gibt es eine Absage und nie einen Auftrag mit der zuletzt geöffneten.

Gefahren gegen den echten ``server.py``, die Knotenansicht in Chromium.
"""
from __future__ import annotations

import base64
import http.client
import json
import shutil
import time
import urllib.parse

import pytest

from aiimaging import projekt
from test_a0851_klick_zum_bild import server_modul  # noqa: F401
from test_a1339_gleicher_name import (_frage, _knotenansicht, _lade as _lade_am_server, _ruf,  # noqa: F401
                                      _waehle_datei, browser, haeuser)
from test_a1423_wohin import DATEI, _laden, _oeffne, lage  # noqa: F401
from test_a1471_nur_mappen import KENNWORT, geraet, modul, platte, rechner  # noqa: F401
from test_a1494_ohne_rueckweg import FELD, NETZ, ZEILE, _hat
from test_a1511_wechsel_sichert import GROESSE, _bereit, _datei, _tippe
from test_a1578_geraet_sichert import _lade, _ohne_erstes_lesen, frisch  # noqa: F401
from test_knotenweg import SZENE

UNTEN = "[...document.querySelectorAll('.k-meldung-text')].map((t) => t.textContent).join(' | ')"
KNOPF = "document.querySelector('[data-testid=render-grundlage]')"
NOCH = "((document.querySelector('[data-testid=modell-noch]') || {}).textContent || '')"
SATZ = "((document.querySelector('[data-testid=modell-satz]') || {}).textContent || '')"
NOCHMALS = "[data-testid=modell-nochmals]"
ABBRUCH = {
    "graph": "wie === 'GET' && w.includes('/graph')",
    "modell": "wie === 'GET' && w.includes('/modell.glb')",
    "netz-weg": "!w.includes('modell-laden')",
}
#: Merkt sich die Adresse jeder Bestellung.
HORCHE = """(() => { window.bestellt = [];
  new PerformanceObserver((l) => l.getEntries().forEach((e) => {
    if (/\\/bruecke\\/jobs(\\?|$)/.test(e.name)) window.bestellt.push(e.name); })).observe({type: 'resource'});
  return 1; })()"""


def _auftraege(wurzel) -> set:
    return set(wurzel.rglob("job.json"))


def _bestelle(tab, wurzel):
    """«Grundlage rendern» drücken; der Name und das Modell des Auftrags, oder ``None`` ohne Auftrag."""
    vorher = _auftraege(wurzel)
    tab.warte_auf(f"!!{KNOPF} && !{KNOPF}.disabled", 30)
    tab.werte(f"({KNOPF}.click(), 1)")
    ende = time.monotonic() + 12
    while time.monotonic() < ende:
        neu = _auftraege(wurzel) - vorher
        if neu:
            assert len(neu) == 1, neu
            ordner = neu.pop().parent
            return (json.loads((ordner / "job.json").read_text(encoding="utf-8"))["mappe"],
                    (ordner / "model.glb").read_bytes())
        # Der Satz einer früheren Absage steht noch einen Moment.
        if time.monotonic() > ende - 9 and "Nichts bestellt" in tab.werte("document.body.innerText"):
            return None
        time.sleep(0.2)
    return None


def _neue_mappe(tab, datei, bricht: str) -> None:
    tab.werte(NETZ)
    _lade(tab, datei)
    tab.werte(f"(window.brich = (w, wie) => {bricht}, 1)")
    tab.klicke("[data-testid=modell-antwort-neue_mappe]")


# ---------------------------------------------------------------------------- Satz 1 und 2


@pytest.mark.parametrize("bricht", list(ABBRUCH))
def test_nach_dem_abbruch_traegt_der_auftrag_die_gezeigte_mappe(browser, lage, haeuser, tmp_path, bricht):
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _neue_mappe(tab, _datei(tmp_path, haeuser[1]), ABBRUCH[bricht])
        tab.warte_auf(f"{NOCH}.includes('«Umbau»')", 40)
        tab.werte("(window.brich = () => false, 1)")
        assert (ort / "haus").is_dir()
        assert _bestelle(tab, tmp_path) == ("Umbau", haeuser[0])


def test_beim_langsamen_laden_traegt_der_auftrag_die_gezeigte_mappe(browser, lage, haeuser, tmp_path):
    """Die neue Mappe ist am Heim-PC schon offen, ihr Modell aber noch unterwegs."""
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _neue_mappe(tab, _datei(tmp_path, haeuser[1]), "false")
        tab.werte("""(() => { const alt = window.fetch; window.fetch = async (w, o) => { const a = await alt(w, o);
          if (String(w).includes('/modell.glb')) { window.haengt = true; await new Promise((f) => { window.weiter = f; }); }
          return a; }; return 1; })()""")
        tab.warte_auf("window.haengt", 30)
        assert _bestelle(tab, tmp_path) == ("Umbau", haeuser[0])
        tab.werte("(window.weiter(), 1)")
        tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        assert _bestelle(tab, tmp_path) == ("haus", haeuser[1])


@pytest.mark.parametrize("bricht_ab", [False, True])
def test_kommt_das_erste_lesen_spaet_wird_erst_danach_bestellt(browser, lage, haeuser, tmp_path, bricht_ab):
    """Bricht dazwischen ein Wechsel ab, bringt das späte Lesen die neue Mappe. Sie passt nicht zum
    gezeigten Graph und wird nicht genommen: bestellt wird dann erst nach «Nochmals versuchen»."""
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _ohne_erstes_lesen(tab, adresse, "spaet")
        if bricht_ab:
            _neue_mappe(tab, _datei(tmp_path, haeuser[1]), ABBRUCH["modell"])
            tab.warte_auf(f"!!document.querySelector('{NOCHMALS}')", 40)
        bereit = f"!!{KNOPF} && !{KNOPF}.disabled"
        assert not tab.werte(bereit), "ohne Modell gibt es nichts zu bestellen"
        # Auch wer am Knopf vorbei bestellt, bekommt vor dem Lesen nichts.
        satz = tab.werte("""fetch('/bruecke/jobs', {method: 'POST', body: new FormData()})
          .then(() => 'angenommen', (e) => e.message)""")
        assert satz.startswith("Nichts bestellt: Die Mappe ist hier noch nicht gelesen."), satz
        tab.werte("(window.brich = () => false, window.kommt(), 1)")
        if bricht_ab:
            time.sleep(3)
            assert not tab.werte(bereit) and not _auftraege(tmp_path)
            tab.werte(f"(document.querySelector('{NOCHMALS}').click(), 1)")
            tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        assert _bestelle(tab, tmp_path) == (("haus", haeuser[1]) if bricht_ab else ("Umbau", haeuser[0]))


def test_die_bestellung_nennt_die_gelesene_mappe_nicht_die_adresse(browser, lage, haeuser, tmp_path):
    adresse, umbau, ort = lage
    _lade_am_server(adresse, haeuser[1], DATEI)
    _ruf(adresse, f"knoten/modell-laden?kennung={_frage(adresse)['kennung']}&antwort=neue_mappe", b"")
    while _laden(adresse)["stand"] == "laeuft":
        time.sleep(0.1)
    fremd = _ruf(adresse, "knoten/mappe")[1]["ort"]
    _oeffne(adresse, umbau)
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        meiner = _ruf(adresse, "knoten/mappe")[1]["ort"]
        tab.werte(HORCHE)
        tab.werte(f"(history.replaceState(null, '', location.pathname + '?ort={fremd}'), 1)")
        assert _bestelle(tab, tmp_path) == ("Umbau", haeuser[0])
        tab.warte_auf("window.bestellt.length > 0", 10)
        frage = urllib.parse.parse_qs(urllib.parse.urlparse(tab.werte("window.bestellt[0]")).query)
        assert frage == {"ort": [meiner]} and meiner != fremd


# ---------------------------------------------------------------------------- Satz 3


def _formular(felder: dict) -> tuple[bytes, str]:
    rumpf = b""
    for name, wert in felder.items():
        datei = '' if name in ("scene", "skizze_info") else f'; filename="{name}.glb"'
        rumpf += f'--a1584\r\nContent-Disposition: form-data; name="{name}"{datei}\r\n\r\n'.encode()
        rumpf += (wert if isinstance(wert, bytes) else json.dumps(wert).encode()) + b"\r\n"
    return rumpf + b"--a1584--\r\n", "multipart/form-data; boundary=a1584"


def _sende(adresse, glb=None, *, szene=None, frage="", **koepfe) -> tuple[int, dict]:
    """Bestellen, wie die Ansicht es tut."""
    rumpf, typ = _formular({"scene": {**SZENE, **(szene or {})}, **({"model": glb} if glb else {})})
    return _ruf(adresse, "bruecke/jobs" + frage, rumpf,
                {"Content-Type": typ, **{k.replace("_", "-"): v for k, v in koepfe.items()}})


@pytest.mark.parametrize("kennzeichen", ["unbekannt", "", "%2e%2e%2fUmbau", "Umbau"])
def test_ein_unbekanntes_kennzeichen_wird_abgelehnt(lage, haeuser, tmp_path, kennzeichen):
    adresse, umbau, ort = lage
    code, d = _sende(adresse, haeuser[0], frage=f"?ort={kennzeichen}")
    assert code == 410 and d["fehler"].startswith("Nichts bestellt: ") and str(tmp_path) not in d["fehler"]
    assert not _auftraege(tmp_path)


def test_eine_verschwundene_mappe_wird_abgelehnt(lage, haeuser, tmp_path):
    adresse, umbau, ort = lage
    meiner = _ruf(adresse, "knoten/mappe")[1]["ort"]
    zweite = ort / "Zweite"
    shutil.copytree(umbau, zweite)
    _oeffne(adresse, zweite)
    shutil.move(str(umbau), str(tmp_path / "weg"))
    assert _sende(adresse, haeuser[0], frage=f"?ort={meiner}")[0] == 410
    (umbau).symlink_to(zweite, target_is_directory=True)       # ein Verweis an ihrer Stelle zählt nicht
    assert _sende(adresse, haeuser[0], frage=f"?ort={meiner}")[0] == 410
    assert not _auftraege(tmp_path)


def test_ein_geraet_bestellt_nicht_aus_einer_mappe_die_es_nicht_sehen_darf(geraet, rechner, platte, haeuser):
    """Das Kennzeichen stammt vom Rechner. Die Absage ist dieselbe wie bei einem erfundenen."""
    fremd = platte / "privat" / "Fremd"
    orte = {name: json.loads(rechner.frage("GET", "/knoten/mappe", ordner=str(ordner))[1])["ort"]
            for name, ordner in (("fremd", fremd), ("hof", platte / "mappen" / "Hof"))}

    def sende(ort):
        return _roh(geraet, f"/bruecke/jobs?ort={ort}", *_formular({"scene": SZENE, "model": haeuser[0]}))

    vorher = _auftraege(platte)
    absage = sende(orte["fremd"])
    assert absage[0] == 410 and absage == sende("erfunden")
    assert "Fremd" not in absage[1]["fehler"] and _auftraege(platte) == vorher
    code, zettel = sende(orte["hof"])           # eine erlaubte, die nicht die zuletzt geöffnete ist
    assert code == 200 and zettel["mappe"] == "Hof"


def test_das_kennzeichen_der_geladenen_mappe_bekommt_nur_wer_sie_sehen_darf(geraet, rechner, platte):
    """Mit einem Kennzeichen liest man die Mappe. Der Stand des Ladens nennt darum keines zu einer fremden."""
    def ort(dienst, mappe):
        for d in (geraet, rechner):
            d.server.RequestHandlerClass.modell_laden = {"stand": "geladen", "datei": "haus.glb", "satz": "da",
                                                         "begonnen": 0, "mappe_pfad": str(mappe)}
        return json.loads(dienst.frage("GET", "/knoten/modell-laden")[1])["laden"].get("ort")

    fremd, hof = platte / "privat" / "Fremd", platte / "mappen" / "Hof"
    assert ort(geraet, fremd) is None and ort(rechner, fremd)
    gemeint = ort(geraet, hof)
    assert json.loads(geraet.frage("GET", "/knoten/mappe", ort=gemeint)[1])["mappe"] == "Hof"


def _roh(dienst, weg, rumpf, typ) -> tuple[int, dict]:
    wer = base64.b64encode(f"{dienst.modul.BENUTZER}:{KENNWORT}".encode()).decode()
    anschluss = dienst.server.server_address[1]
    leitung = (http.client.HTTPConnection("127.0.0.1", anschluss, timeout=10) if dienst.kontext is None
               else http.client.HTTPSConnection("127.0.0.1", anschluss, timeout=10, context=dienst.kontext))
    try:
        leitung.request("POST", weg, rumpf, {"Authorization": f"Basic {wer}", **dienst.koepfe,
                                             "Content-Type": typ})
        antwort = leitung.getresponse()
        return antwort.status, json.loads(antwort.read())
    finally:
        leitung.close()


def test_kennt_der_server_die_mappe_nicht_mehr_steht_sein_satz_am_knoten(browser, lage, haeuser, tmp_path,
                                                                      server_modul):
    """Der Server ist neu gestartet und hat eine andere Mappe offen."""
    adresse, umbau, ort = lage
    zweite = ort / "Zweite"
    shutil.copytree(umbau, zweite)
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        assert _bestelle(tab, tmp_path) == ("Umbau", haeuser[0])
        _oeffne(adresse, zweite)
        server_modul.Flaeche.orte.clear()
        assert _bestelle(tab, tmp_path) is None
        assert "ist auf dem Heim-PC nicht mehr zu finden" in tab.werte("document.body.innerText")
        assert len(_auftraege(tmp_path)) == 1


# ---------------------------------------------------------------------------- Satz 4


@pytest.mark.parametrize("wie", ["gelesen", "spaet"])
def test_zwei_mappen_gleichen_namens_werden_am_ort_erkannt(browser, lage, haeuser, tmp_path, wie):
    """Offen ist «Umbau» anderswo, sein Modell ist da oder fehlt noch. Der Wechsel bricht ab, und ein
    anderes Gerät öffnet das zweite «Umbau» mit dem anderen Haus."""
    adresse, umbau, ort = lage
    meine = tmp_path / "anderswo" / "Umbau"
    meine.parent.mkdir()
    shutil.move(str(umbau), str(meine))
    _oeffne(adresse, meine)
    _lade_am_server(adresse, haeuser[1], DATEI)
    _ruf(adresse, f"knoten/modell-laden?kennung={_frage(adresse)['kennung']}&antwort=neue_mappe", b"")
    while _laden(adresse)["stand"] == "laeuft":
        time.sleep(0.1)
    zweite = ort / "Umbau"
    (ort / _laden(adresse)["mappe"]).rename(zweite)
    _oeffne(adresse, meine)
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        if wie == "gelesen":
            _bereit(tab)
        else:
            _ohne_erstes_lesen(tab, adresse, wie)
        _tippe(tab, "Merksatz")
        time.sleep(2)
        tab.werte(NETZ)
        _waehle_datei(tab, _datei(tmp_path, haeuser[1]))
        tab.warte_auf("!!document.querySelector('[data-testid^=modell-antwort]')", 30)
        tab.werte(f"(window.brich = (w, wie) => {ABBRUCH['modell']}, 1)")
        tab.klicke("[data-testid=modell-antwort-neue_mappe]")
        tab.warte_auf(f"!!document.querySelector('{NOCHMALS}')", 40)
        _oeffne(adresse, zweite)
        tab.werte("(window.brich = () => false, window.kommt && window.kommt(), 1)")
        time.sleep(3)
        if wie == "gelesen":
            assert _bestelle(tab, tmp_path) == ("Umbau", haeuser[0])
        else:
            assert "gleichen Namens wird nicht gezeigt" in tab.werte(UNTEN + f" + {SATZ}") \
                or not tab.werte(f"{ZEILE} + {NOCH}")
            assert not tab.werte(f"!!{KNOPF} && !{KNOPF}.disabled")
            assert not _auftraege(tmp_path)
    assert _hat(meine, "Merksatz") and not _hat(zweite, "Merksatz")


def test_modell_und_graph_aus_zwei_mappen_werden_nicht_bestellt(browser, lage, haeuser, tmp_path):
    """Zwischen dem Lesen des Modells und dem des Graphen öffnet ein anderes Gerät die gleichnamige."""
    adresse, umbau, ort = lage
    zweite = tmp_path / "anderswo" / "Umbau"
    zweite.parent.mkdir()
    shutil.copytree(umbau, zweite)
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        tab.rufe("Page.enable")
        tab.rufe("Page.addScriptToEvaluateOnNewDocument", source="""(() => { const alt = window.fetch;
          const frei = new Promise((f) => { window.graphKommt = f; });
          window.fetch = async (w, o) => { if (String(w) === './graph') await frei; return alt(w, o); }; })();""")
        tab.gehe(adresse + "knoten/?")
        tab.warte_auf("!!window.graphKommt", 30)
        time.sleep(3)
        _oeffne(adresse, zweite)
        tab.werte("(window.graphKommt(), 1)")
        _bereit(tab)
        assert _bestelle(tab, tmp_path) is None
        assert "gehören nicht zur selben Mappe" in tab.werte("document.body.innerText")
        assert not _auftraege(tmp_path)


# ---------------------------------------------------------------------------- Satz 5


@pytest.mark.parametrize("bricht", ["graph", "netz-weg"])
def test_der_knoten_sagt_es_und_versucht_es_auf_knopfdruck_noch_einmal(browser, lage, haeuser, tmp_path, bricht):
    """Zwischen Abbruch und neuem Versuch öffnet ein anderes Gerät eine dritte Mappe."""
    adresse, umbau, ort = lage
    dritte = ort / "Dritte"
    shutil.copytree(umbau, dritte)
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _neue_mappe(tab, _datei(tmp_path, haeuser[1]), ABBRUCH[bricht])
        tab.warte_auf(f"!!document.querySelector('{NOCHMALS}')", 40)
        satz = "Die neue Mappe «haus» ist angelegt, hier aber noch nicht gelesen. Hier bleibt «Umbau» offen"
        assert satz in tab.werte(SATZ) and satz in tab.werte(UNTEN)
        # Der Knopf ist zu sehen und nicht verdeckt oder abgeschnitten.
        assert tab.werte(f"""(() => {{ const k = document.querySelector('{NOCHMALS}'), r = k.getBoundingClientRect();
          const s = k.closest('[data-testid=modell-laden]').getBoundingClientRect();
          return r.width > 0 && r.right <= s.right + 1 && k.textContent === 'Nochmals versuchen'; }})()""")
        # Noch immer kein Netz: Er versucht es wirklich, und der Knopf kommt wieder.
        tab.werte("(() => { const alt = window.brich; window.wieder = 0; "
                  "window.brich = (w, wie) => alt(w, wie) && ++window.wieder > 0; return 1; })()")
        tab.werte(f"(document.querySelector('{NOCHMALS}').click(), 1)")
        tab.warte_auf("window.wieder > 0", 20)
        tab.warte_auf(f"!!document.querySelector('{NOCHMALS}') && {NOCH}.includes('«Umbau»')", 40)
        _oeffne(adresse, dritte)
        tab.werte("(window.brich = () => false, 1)")
        tab.werte(f"(document.querySelector('{NOCHMALS}').click(), 1)")
        tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        time.sleep(1)
        assert _bestelle(tab, tmp_path) == ("haus", haeuser[1])
        _tippe(tab, "Nachher")
        time.sleep(3)
    assert _hat(ort / "haus", "Nachher") and not _hat(umbau, "Nachher") and not _hat(dritte, "Nachher")


def test_nochmals_liest_die_abgebrochene_mappe_auch_wenn_eine_zweite_so_heisst(browser, lage, haeuser, tmp_path):
    """Dazwischen öffnet ein anderes Gerät eine andere Mappe, die ebenfalls «haus» heisst."""
    adresse, umbau, ort = lage
    fremd = tmp_path / "anderswo" / "haus"
    fremd.parent.mkdir()
    shutil.copytree(umbau, fremd)
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _neue_mappe(tab, _datei(tmp_path, haeuser[1]), ABBRUCH["modell"])
        tab.warte_auf(f"!!document.querySelector('{NOCHMALS}')", 40)
        _oeffne(adresse, fremd)
        tab.werte("(window.brich = () => false, 1)")
        tab.werte(f"(document.querySelector('{NOCHMALS}').click(), 1)")
        tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        time.sleep(1)
        assert _bestelle(tab, tmp_path) == ("haus", haeuser[1])
        _tippe(tab, "Nachher")
        time.sleep(3)
    assert _hat(ort / "haus", "Nachher") and not _hat(fremd, "Nachher") and not _hat(umbau, "Nachher")


@pytest.mark.parametrize("danach", ["karte-zu", "neu-geladen", "andere-datei-doch-nicht"])
def test_nach_dem_abbruch_ist_nichts_gesperrt(browser, lage, haeuser, tmp_path, danach):
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _neue_mappe(tab, _datei(tmp_path, haeuser[1]), ABBRUCH["modell"])
        tab.warte_auf(f"!!document.querySelector('{NOCHMALS}')", 40)
        tab.werte("(window.brich = () => false, 1)")
        if danach == "karte-zu":
            assert tab.werte("""(() => { let k = document.querySelector('[data-testid=modell-nochmals-unten]');
              while (k && !k.querySelector('[aria-label*=chliess]')) k = k.parentElement;
              if (k) k.querySelector('[aria-label*=chliess]').click(); return !!k; })()""")
            tab.warte_auf("!document.querySelector('[data-testid=modell-nochmals-unten]')", 10)
        elif danach == "neu-geladen":
            tab.gehe(tab.werte("location.href"))
            _bereit(tab)
        else:
            _waehle_datei(tab, _datei(tmp_path, haeuser[1]))
            tab.warte_auf("!!document.querySelector('[data-testid=modell-antwort-nichts]')", 30)
            tab.klicke("[data-testid=modell-antwort-nichts]")
            time.sleep(1)
        assert _bestelle(tab, tmp_path) == ("Umbau", haeuser[0])
        if danach == "karte-zu":
            tab.werte(f"(document.querySelector('{NOCHMALS}').click(), 1)")
            tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
            assert _bestelle(tab, tmp_path) == ("haus", haeuser[1])


def test_ohne_kennzeichen_wird_nach_dem_abbruch_nichts_bestellt(browser, lage, haeuser, tmp_path):
    """Ein älterer Heim-PC nennt keines. Er nähme die zuletzt geöffnete, also die neue."""
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        tab.rufe("Page.enable")
        tab.rufe("Page.addScriptToEvaluateOnNewDocument", source="""(() => { const alt = window.fetch;
          window.fetch = async (w, o) => { const a = await alt(w, o), p = new URL(String(w.url || w), location.href).pathname;
            if (!/\\/knoten\\/(mappe|modell-laden)$/.test(p) || !a.ok) return a;
            const d = await a.json(); delete d.ort; if (d.laden) delete d.laden.ort;
            return new Response(JSON.stringify(d), {status: a.status}); }; })();""")
        tab.gehe(adresse + "knoten/?")
        _bereit(tab)
        assert _bestelle(tab, tmp_path) == ("Umbau", haeuser[0]), "ohne Abbruch wie bisher"
        _neue_mappe(tab, _datei(tmp_path, haeuser[1]), ABBRUCH["modell"])
        tab.warte_auf(f"!!document.querySelector('{NOCHMALS}')", 40)
        tab.werte("(window.brich = () => false, 1)")
        assert _bestelle(tab, tmp_path) is None and len(_auftraege(tmp_path)) == 1
        assert "Zuerst am Modell-Knoten «Nochmals versuchen»" in tab.werte("document.body.innerText")
        tab.werte(f"(document.querySelector('{NOCHMALS}').click(), 1)")
        tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        assert _bestelle(tab, tmp_path) == ("haus", haeuser[1])


def test_war_schon_das_nachfragen_abgebrochen_geht_es_ebenso_weiter(browser, lage, haeuser, tmp_path):
    adresse, umbau, ort = lage
    with _knotenansicht(browser, adresse, GROESSE) as tab:
        _bereit(tab)
        _neue_mappe(tab, _datei(tmp_path, haeuser[1]), "wie === 'GET'")
        tab.warte_auf(f"!!document.querySelector('{NOCHMALS}')", 40)
        tab.werte("(window.brich = () => false, 1)")
        assert _bestelle(tab, tmp_path) == ("Umbau", haeuser[0])
        tab.werte("(document.querySelector('[data-testid=modell-nochmals-unten]').click(), 1)")
        tab.warte_auf(f"{ZEILE}.includes('«haus»')", 30)
        assert _bestelle(tab, tmp_path) == ("haus", haeuser[1])


# ---------------------------------------------------------------------------- Satz 6: wie bisher


@pytest.fixture
def zwei(lage, haeuser):
    """«Umbau» ist in der Ansicht offen, am Heim-PC inzwischen «Zweite» ohne Skizze."""
    adresse, umbau, ort = lage
    meiner = _ruf(adresse, "knoten/mappe")[1]["ort"]
    zweite = ort / "Zweite"
    shutil.copytree(umbau, zweite)
    (zweite / "skizze_001.png").unlink()
    p = projekt.oeffne(zweite)["projekt"]
    p["skizzen"] = []
    projekt.speichere(p, zweite)
    _oeffne(adresse, zweite)
    return adresse, umbau, ort, f"?ort={meiner}"


def test_die_mappe_am_mac_nennt_sich_selbst(zwei, haeuser):
    adresse, umbau, ort, frage = zwei
    for f in ("", frage, "?ort=unbekannt"):
        code, zettel = _sende(adresse, haeuser[0], frage=f, X_Mappe_Am_Mac="Turm")
        assert code == 200 and zettel["mappe"] == "Turm", (f, zettel)


def test_eine_variante_ohne_modell_nimmt_das_ihrer_grundlage(zwei, haeuser, tmp_path):
    adresse, umbau, ort, frage = zwei
    code, erste = _sende(adresse, haeuser[0], frage=frage)
    assert code == 200 and erste["mappe"] == "Umbau"
    ordner = next(p.parent for p in _auftraege(tmp_path) if p.parent.name == erste["job_id"])
    kennung = "gl-0123456789abcdef"
    (ordner / "render-result.json").write_text(json.dumps({"grundlage": {"id": kennung}}), encoding="utf-8")
    code, d = _sende(adresse, szene={"vis": {**SZENE["vis"], "grundlage": kennung}}, frage=frage)
    assert code == 200, d
    assert d["mappe"] == "Umbau"
    neu = next(p.parent for p in _auftraege(tmp_path) if p.parent.name == d["job_id"])
    assert (neu / "model.glb").read_bytes() == haeuser[0]


def test_eine_skizze_wird_in_ihrer_mappe_gerechnet(zwei, haeuser, tmp_path):
    adresse, umbau, ort, frage = zwei
    szene = {"skizze": {"quelle": "mappe", "name": "skizze_001.png"}}
    code, d = _sende(adresse, haeuser[0], szene=szene, frage=frage)
    assert code == 200, d
    assert d["mappe"] == "Umbau"
    assert _sende(adresse, haeuser[0], szene=szene)[0] == 400      # die zuletzt geöffnete hat sie nicht


def test_in_der_reihe_behaelt_jeder_auftrag_seine_mappe(zwei, haeuser):
    adresse, umbau, ort, frage = zwei
    zettel = [_sende(adresse, haeuser[0], frage=f)[1] for f in (frage, "", frage)]
    assert [z["mappe"] for z in zettel] == ["Umbau", "Zweite", "Umbau"]
    for z in zettel:
        code, frei = _ruf(adresse, f"bruecke/jobs/{z['job_id']}/approve",
                          json.dumps({"approval_token": z["approval_token"]}).encode(),
                          {"Content-Type": "application/json"})
        assert code == 200 and frei["status"] == "queued", frei
    assert [_ruf(adresse, f"bruecke/jobs/{z['job_id']}")[1]["mappe"] for z in zettel] == ["Umbau", "Zweite", "Umbau"]
