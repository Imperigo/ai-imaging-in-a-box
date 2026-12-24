"""A1585 — Die Mac-App fragt nach offenen Strichen, egal welche Ansicht gerade offen ist.

Ohne Tafel zaehlt der Speicher der Seite: auf jeder Seite, die der Heim-PC liefert. Beim Wechsel zu den
Knoten bleiben die Striche dort, also fragt die App nicht, merkt sich aber, dass es sie gibt.
Dieselben drei Teile wie bei A1536: die Seite im Browser, der Waechter mit nachgestelltem Fenster, die
Wege am Quelltext.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time

import pytest

from test_a1285_bericht_knopf import _Flaeche, _mappe, _Offen, browser, server_modul  # noqa: F401
from test_a1483_striche import PUNKTE, RUHT, _klicke, _oeffne, _skizzen, _zeichne
from test_a1523_striche_bleiben import ANGEBOTE, WEG, _gespeichert
from test_a1536_mac_fragt import ATTRAPPE, KERN, MAC, _code, _frage, _neu_geladen, dienst  # noqa: F401

NICHTS = {"tafel": False, "mappen": []}
NAME = "mappenName(offenerOrdner)"


def _wechsel() -> str:
    """Die Frage vor dem Wechsel zu den Knoten; sie enthaelt die gewoehnliche."""
    text = (KERN / "Schliessfrage.swift").read_text(encoding="utf-8")

    def rumpf(name: str) -> str:
        zeilen = re.search(rf"static let {name} = (.*?)\n\n", text, re.S).group(1)
        return "".join(rumpf("skript") if wort else satz
                       for satz, wort in re.findall(r'"([^"]*)"|\b(skript)\b', zeilen))
    return "(async () => {" + rumpf("wechselskript") + "})().catch(() => null)"


def _gehe(tab, adresse: str) -> None:
    """Die Ansicht laedt eine andere Adresse, ohne dass die Seite den Menschen fragt."""
    tab.werte(f"(globalThis.onbeforeunload = null, globalThis.alt = 1, "
              f"setTimeout(() => {{ location.href = {json.dumps(adresse)}; }}, 10), 1)")
    time.sleep(0.2)
    tab.warte_auf("globalThis.alt !== 1 && document.readyState === 'complete'", frist=20)


# ============================================================ 1 · die Antwort der Seite

def test_angebot_dann_knopf_knotenansicht_die_striche_zaehlen(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        _neu_geladen(tab)
        name, hier = tab.werte(NAME), tab.werte("location.href")
        _klicke(tab, "#knoten")
        tab.warte_auf("location.pathname.startsWith('/knoten') && document.readyState === 'complete'", frist=20)
        assert tab.werte("!document.getElementById('tafel')")
        assert tab.werte(_frage()) == {"tafel": False, "mappen": [name]}
        _gehe(tab, hier)
        tab.warte_auf(f"{RUHT} && {ANGEBOTE} === 1", frist=20)
        _klicke(tab, WEG)
        tab.warte_auf(f"{ANGEBOTE} === 0")
        _klicke(tab, "#knoten")
        tab.warte_auf("location.pathname.startsWith('/knoten') && document.readyState === 'complete'", frist=20)
        assert tab.werte(_frage()) == NICHTS


def test_jede_seite_des_heim_pc_nennt_die_mappe(browser, server_modul, tmp_path):  # noqa: F811
    """Alle lesenden Wege des Servers, dazu die Knotenansicht und ein Weg, den es nicht gibt."""
    mappe = _mappe(tmp_path)
    wege = [*server_modul.WEGTAFEL_LESEN, server_modul.WEG_WARTESCHLANGE, server_modul.WEG_KNOTEN + "/",
            server_modul.WEG_KNOTEN_MAPPE, server_modul.WEG_KNOTEN_GRAPH, "/gibt-es-nicht"]
    assert server_modul.WEG_KOPPELN in wege and len(wege) >= 14
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, 1024, 640) as tab:
        assert tab.werte(_frage()) == NICHTS
        _zeichne(tab)
        _gespeichert(tab)
        for weg in wege:
            _gehe(tab, adresse.rstrip("/") + weg)
            assert tab.werte("location.pathname") == weg, weg
            assert tab.werte(_frage()) == {"tafel": False, "mappen": [mappe.name]}, weg
            assert tab.werte(_wechsel()) == {"tafel": False, "mappen": [mappe.name]}, weg


def test_nachsehen_ohne_speicher_legt_keinen_an(browser, server_modul, tmp_path):  # noqa: F811
    """Ein leer angelegter Speicher naehme spaeter keinen Strich mehr an."""
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse, _Offen(browser, adresse, 1024, 640) as tab:
        _gehe(tab, adresse + "knoten/")
        tab.werte("""new Promise((f) => { const w = indexedDB.deleteDatabase('visbox-skizzen');
          w.onsuccess = w.onerror = w.onblocked = () => f(1); })""")
        assert tab.werte(_frage()) == NICHTS and tab.werte(_wechsel()) == NICHTS
        assert tab.werte("indexedDB.databases().then((d) => d.filter((e) => e.name === 'visbox-skizzen').length)") == 0
        _gehe(tab, adresse)
        tab.warte_auf(RUHT, frist=20)
        _zeichne(tab)
        _gespeichert(tab)


def test_wo_der_speicher_nicht_zu_sehen_ist_sagt_die_seite_das(browser, dienst):  # noqa: F811
    """Wie die Knoten aus dem Buendel (``visbox://``): Dort gilt, was sich die App gemerkt hat."""
    with _Offen(browser, dienst, 1024, 640) as tab:
        tab.gehe("about:blank")
        tab.warte_auf("location.href === 'about:blank' && document.readyState === 'complete'")
        for frage in _frage(), _wechsel():
            assert tab.werte(frage) == {"tafel": False, "mappen": None}


def test_ein_unlesbarer_speicher_ohne_tafel_heisst_unklar(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        _gehe(tab, dienst + "knoten/")
        tab.werte("indexedDB.open = () => { throw new Error('gesperrt'); }; 0")
        assert tab.werte(_frage()) is None and tab.werte(_wechsel()) is None


# ------------------------------------------------------------ der Wechsel zu den Knoten

def test_beim_wechsel_liegt_die_tafel_im_speicher_und_kommt_wieder(browser, dienst):  # noqa: F811
    """Auch der letzte Strich: Die Antwort kommt erst, wenn er liegt."""
    with _Offen(browser, dienst, 1024, 640) as tab:
        assert tab.werte(_wechsel()) == NICHTS
        name, hier = tab.werte(NAME), tab.werte("location.href")
        _zeichne(tab)
        punkte = tab.werte(PUNKTE)
        assert tab.werte(_frage()) == {"tafel": True, "mappen": []}, "zum Schliessen zaehlt die Tafel"
        assert tab.werte(_wechsel()) == {"tafel": False, "mappen": [name]}
        tab.werte("(globalThis.onpagehide = null, 1)")          # nur, was schon liegt, zaehlt
        _gehe(tab, "about:blank")
        _gehe(tab, hier)
        tab.warte_auf(f"{RUHT} && {ANGEBOTE} === 1", frist=20)
        assert punkte > 0


def test_beim_wechsel_zaehlen_auch_andere_mappen(browser, server_modul, tmp_path):  # noqa: F811
    erste, zweite = _mappe(tmp_path), _mappe(tmp_path / "b", "Zweite")
    # In derselben Sekunde angelegt gälten beide als Kopien, und die Striche der ersten stünden zur Wahl (A1558).
    datei = zweite / "projekt.json"
    datei.write_text(json.dumps({**json.loads(datei.read_text(encoding="utf-8")),
                                 "angelegt": "2030-01-01T00:00:00Z"}), encoding="utf-8")
    with _Flaeche(server_modul, erste) as adresse, _Offen(browser, adresse, 1024, 640) as tab:
        _neu_geladen(tab)
        _oeffne(tab, zweite)
        tab.warte_auf(f"zielMappe() === {json.dumps(str(zweite))} && {RUHT} && {ANGEBOTE} === 0")
        assert tab.werte(_wechsel()) == {"tafel": False, "mappen": [erste.name]}
        _zeichne(tab)
        assert tab.werte(_wechsel()) == {"tafel": False, "mappen": [erste.name, zweite.name]}


def _legt_ab(tab, server_modul, monkeypatch, dauer: float) -> None:  # noqa: F811
    """Ein Strich, «In die Mappe legen», und der Heim-PC braucht ``dauer`` Sekunden dafuer."""
    echt = server_modul.Flaeche._skizze
    monkeypatch.setattr(server_modul.Flaeche, "_skizze", lambda s, w: (time.sleep(dauer), echt(s, w))[1])
    _zeichne(tab)
    _gespeichert(tab)
    tab.werte("(document.getElementById('skizzeAblegen').click(), 1)")


@pytest.mark.parametrize("dauer", [0.1, 0.5, 1.0])
def test_wechsel_waehrend_des_ablegens_wartet_darauf(  # noqa: F811
        browser, server_modul, tmp_path, monkeypatch, dauer):
    """Sonst boete die Seite dieselben Striche nachher noch einmal an, und die App fragte danach."""
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, 1024, 640) as tab:
        hier = tab.werte("location.href")
        _legt_ab(tab, server_modul, monkeypatch, dauer)
        assert tab.werte(_wechsel()) == NICHTS
        _gehe(tab, "about:blank")
        _gehe(tab, hier)
        tab.warte_auf(RUHT, frist=20)
        assert tab.werte(_frage()) == NICHTS and tab.werte(ANGEBOTE) == 0
        assert len(_skizzen(mappe)) == 1


def test_dauert_das_ablegen_zu_lange_bleiben_die_striche_aufbewahrt(  # noqa: F811
        browser, server_modul, tmp_path, monkeypatch):
    """Die Antwort kommt vor der Frist der App, und die Striche liegen dann im Speicher."""
    with _Flaeche(server_modul, _mappe(tmp_path)) as adresse, _Offen(browser, adresse, 1024, 640) as tab:
        name = tab.werte(NAME)
        _legt_ab(tab, server_modul, monkeypatch, 4)
        dauer = tab.werte("(async () => { const t = performance.now(), a = await " + _wechsel()
                          + "; return [a, (performance.now() - t) / 1000]; })()")
        assert dauer[0] == {"tafel": False, "mappen": [name]}
        assert dauer[1] < 2, "danach fragt die App, ohne es zu wissen"


def test_ohne_ablegen_wartet_der_wechsel_nicht(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        _zeichne(tab)
        _gespeichert(tab)
        tab.werte("(document.getElementById('stand').textContent = 'Atelier, 3 Bilder', 1)")
        assert tab.werte("(async () => { const t = performance.now(); await " + _wechsel()
                         + "; return (performance.now() - t) / 1000; })()") < 0.8


def test_der_wechsel_wartet_auf_ein_laufendes_sichern(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        name = tab.werte(NAME)
        _zeichne(tab)
        _gespeichert(tab)
        tab.werte("(zwischen.schreibt = true, setTimeout(() => { zwischen.schreibt = false; }, 300), 1)")
        assert tab.werte(_wechsel()) == {"tafel": False, "mappen": [name]}


def test_was_sich_nicht_aufbewahren_laesst_meldet_der_wechsel(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        tab.werte("IDBObjectStore.prototype.put = () => { throw new Error('voll'); }; 0")
        assert tab.werte(_wechsel()) == NICHTS
        _zeichne(tab)
        assert tab.werte(_wechsel()) == {"tafel": True, "mappen": []}


def test_eine_aeltere_seite_bleibt_unklar(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        tab.werte("globalThis.nichtAbgelegt = undefined; 0")
        assert tab.werte(_frage()) is None and tab.werte(_wechsel()) is None


# ============================================================ 2 · der Waechter

ABLAUF = """
import Foundation
func laufe(_ s: TimeInterval = 0.1) {
    let bis = Date().addingTimeInterval(s)
    while Date() < bis { _ = RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.02)) }
}
func pruefe(_ ja: Bool, _ was: String) { print(ja ? "gut" : "SCHLECHT", was) }
final class Ruhig: NSObject, NSWindowDelegate {
    func windowShouldClose(_ f: NSWindow) -> Bool { true }
    func windowDidBecomeKey(_ n: Notification) {}
}
let w = Schliesswaechter.gemeinsam, schluss = Schlusswache(), fenster = NSWindow(), ruhig = Ruhig()
var seite: WKWebView! = WKWebView()
fenster.delegate = ruhig
Fensterwache.haengeAn(fenster)
let wache = fenster.delegate!
var bei = "Seite"
func fragen() -> Int { NSAlert.gezeigt.count }
func letzte() -> NSAlert { NSAlert.gezeigt.last! }
func sagt(_ tafel: Bool, _ mappen: [String]?) -> Any { ["tafel": tafel, "mappen": mappen ?? NSNull()] as [String: Any] }
func aufSeite() { w.seite = seite; bei = "Seite" }
let kopf = Seitenkopf(kopfzeile: "", zurueckZuDenKnoten: { bei = "Knoten"; w.seite = nil }, zurueck: { bei = "Start" })
func startAusDenKnoten() { Schliesswaechter.nachFrage { bei = "Start" } }

// Ohne Striche nirgends eine Frage.
aufSeite(); seite.wechsel = sagt(false, []); kopf.zurueckZuDenKnoten(); laufe()
pruefe(bei == "Knoten" && fragen() == 0 && w.frei, "ohne Striche: zu den Knoten, keine Frage")
pruefe(wache.windowShouldClose(fenster) && schluss.applicationShouldTerminate(NSApp) == .terminateNow, "und dort endet alles sofort")
startAusDenKnoten()
pruefe(bei == "Start" && fragen() == 0, "und zur Startansicht sofort")

// Mit Strichen: der Wechsel fragt nicht, alles danach schon.
aufSeite(); seite.wechsel = sagt(false, ["Turm"]); kopf.zurueckZuDenKnoten(); laufe()
pruefe(bei == "Knoten" && fragen() == 0 && !w.frei, "aufbewahrt: zu den Knoten ohne Frage, gemerkt")
pruefe(!wache.windowShouldClose(fenster) && fenster.zu == 0, "Fenster zu bei den Knoten: wartet"); laufe()
pruefe(fragen() == 1 && fenster.zu == 0 && letzte().messageText.contains("«Turm»"), "gefragt, mit der Mappe, Fenster bleibt")
pruefe(letzte().knoepfe.map(\\.titel) == ["Abbrechen", "Verwerfen"] && letzte().knoepfe[0].keyEquivalent == "\\u{1b}", "Escape bricht ab")
pruefe(schluss.applicationShouldTerminate(NSApp) == .terminateLater, "Beenden bei den Knoten: wartet"); laufe()
pruefe(fragen() == 2 && NSApp.antworten == [false], "gefragt, App bleibt")
startAusDenKnoten(); laufe()
pruefe(fragen() == 3 && bei == "Knoten", "zur Startansicht: gefragt, bleibt bei den Knoten")

// Wieder auf der Seite: solange sie nicht geladen ist, gilt das Gemerkte, danach ihre Antwort.
aufSeite(); seite.antwort = sagt(false, nil)
_ = wache.windowShouldClose(fenster); laufe()
pruefe(fragen() == 4 && letzte().messageText.contains("«Turm»"), "die Seite kam nicht: das Gemerkte gilt")
seite.antwort = sagt(false, [])
var weiter: [Bool] = []
w.frage { weiter.append($0) }; laufe()
pruefe(fragen() == 4 && weiter == [true], "inzwischen abgelegt: keine Frage")
seite.wechsel = sagt(false, []); kopf.zurueckZuDenKnoten(); laufe()
pruefe(w.frei, "und beim naechsten Wechsel vergessen")

// Laesst sich die Tafel nicht aufbewahren, fragt der Wechsel; «Verwerfen» steht dort nicht.
aufSeite(); seite.wechsel = sagt(true, []); kopf.zurueckZuDenKnoten(); laufe()
pruefe(fragen() == 5 && bei == "Seite", "nicht aufbewahrt: gefragt, zurueck")
pruefe(letzte().knoepfe.map(\\.titel) == ["Zurück zur Skizze", "Trotzdem zu den Knoten"], "ohne «Verwerfen»")
NSAlert.druck = .alertSecondButtonReturn
kopf.zurueckZuDenKnoten(); laufe()
pruefe(fragen() == 6 && bei == "Knoten" && !w.frei, "trotzdem gegangen: im Zweifel wird spaeter gefragt")
NSAlert.druck = .alertFirstButtonReturn
_ = wache.windowShouldClose(fenster); laufe()
pruefe(fragen() == 7 && letzte().messageText.contains("Vielleicht"), "gefragt, ohne etwas zu behaupten")

// Eine aeltere oder stumme Seite: wie bisher eine Frage, und danach bleibt der Zweifel.
aufSeite(); seite.wechsel = nil; kopf.zurueckZuDenKnoten(); laufe()
pruefe(fragen() == 8 && bei == "Seite" && letzte().messageText.contains("antwortet"), "ohne Antwort: gefragt")

// Verworfen: Fenster und App enden mit einer einzigen Frage.
seite.wechsel = sagt(false, ["Turm"]); kopf.zurueckZuDenKnoten(); laufe()
NSAlert.druck = .alertSecondButtonReturn
_ = wache.windowShouldClose(fenster); laufe()
pruefe(fragen() == 9 && fenster.zu == 1 && schluss.applicationShouldTerminate(NSApp) == .terminateNow, "verworfen: zu, keine zweite Frage")
wache.windowDidBecomeKey(Notification(name: Notification.Name("k")))
pruefe(!w.frei, "kommt das Fenster wieder, gilt das Gemerkte wieder")
startAusDenKnoten(); laufe()
pruefe(fragen() == 10 && bei == "Start", "Startansicht: verworfen")
w.vergiss(WKWebView())
pruefe(!w.frei, "eine fremde Ansicht aendert nichts")
w.vergiss(seite)
pruefe(w.frei, "die Ansicht ist weg, und mit ihr der Speicher")

// Bei den Knoten kommt die Frage erst nach dem Rueckweg: Fenster und App warten dann schon.
aufSeite(); seite.wechsel = sagt(false, ["Turm"]); kopf.zurueckZuDenKnoten(); laufe()
startAusDenKnoten()
pruefe(fragen() == 10 && bei == "Knoten", "noch keine Frage, solange der Aufruf laeuft"); laufe()
pruefe(fragen() == 11 && bei == "Start", "danach kommt sie")
"""


@pytest.mark.skipif(not shutil.which("swiftc"), reason="kein Swift-Uebersetzer")
def test_der_waechter_merkt_sich_die_letzte_auskunft(tmp_path):
    echt = (MAC / "Start" / "Schliesswaechter.swift").read_text(encoding="utf-8")
    # Wie bei A1536: Ohne Objective-C gibt es keine freiwilligen Methoden und kein Weiterreichen.
    echt = re.sub(r"^import (AppKit|VisboxKern|WebKit)\n", "import Foundation\n", echt, flags=re.M)
    echt = re.sub(r"\n    override nonisolated func responds.*?\n    }\n\n    override nonisolated func "
                  r"forwardingTarget.*?\n    }\n", "\n", echt, count=1, flags=re.S)
    echt = echt.replace("@MainActor\n", "").replace("windowShouldClose?(", "windowShouldClose(").replace(
        "windowDidBecomeKey?(", "windowDidBecomeKey(")
    attrappe = ATTRAPPE.replace("precondition(s == Schliessfrage.skript)",
                                "let antwort = s == Schliessfrage.wechselskript ? wechsel : antwort").replace(
        "var antwort: Any?,", "var antwort: Any?, wechsel: Any?,")
    assert attrappe.count("wechsel") == 3
    # DER KOPF UEBER DER SEITE, ohne sein Aussehen: So sind es seine beiden echten Wege.
    kopf = (MAC / "Start" / "Arbeitsansicht.swift").read_text(encoding="utf-8")
    kopf = re.search(r"struct Seitenkopf: View \{(.*?)\n    var body", kopf, re.S).group(1)
    for name, text in {"waechter": echt, "attrappe": attrappe, "main": ABLAUF,
                       "kopf": "import Foundation\nstruct Seitenkopf {" + kopf + "}\n",
                       "frage": (KERN / "Schliessfrage.swift").read_text(encoding="utf-8")}.items():
        (tmp_path / f"{name}.swift").write_text(text, encoding="utf-8")
    bau = subprocess.run(["swiftc", "-swift-version", "5", "-o", "probe", *(p.name for p in tmp_path.glob("*.swift"))],
                         cwd=tmp_path, capture_output=True, text=True, timeout=300)
    assert bau.returncode == 0, bau.stderr[-3000:]
    lauf = subprocess.run([tmp_path / "probe"], capture_output=True, text=True, timeout=60)
    zeilen = lauf.stdout.splitlines()
    assert lauf.returncode == 0 and len(zeilen) == ABLAUF.count("\npruefe("), lauf.stdout + lauf.stderr
    assert not [z for z in zeilen if not z.startswith("gut ")], lauf.stdout


# ============================================================ 3 · die Wege

def test_auch_der_weg_von_den_knoten_zur_startansicht_fragt():
    ansicht = _code("Start", "Arbeitsansicht.swift")
    wunsch = ansicht[ansicht.index("case .oeffne(.startansicht):"):]
    assert wunsch.splitlines()[1].strip().startswith("Schliesswaechter.nachFrage(zurueck)")
    geht = ansicht[ansicht.index("static func dismantleNSView"):]
    assert "Schliesswaechter.gemeinsam.vergiss(ansicht)" in geht[:geht.index("\n    }")]


def test_verwerfen_steht_nur_vor_dem_ende_des_speichers():
    code = _code("Start", "Schliesswaechter.swift")
    assert code.count("Schliessfrage.verwerfen") == 1
    wechsel = code[code.index("func wechsle("):]
    assert "Schliessfrage.verwerfen" not in wechsel[:wechsel.index("\n    }")]
