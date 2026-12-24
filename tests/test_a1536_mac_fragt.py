"""A1536 — Die Mac-App fragt, bevor nicht abgelegte Striche verloren gehen.

Drei Teile: was die Seite auf die Frage der App antwortet (im echten Browser), was der Waechter der App
daraus macht (sein echter Quelltext, mit nachgestelltem Fenster, wo ein Swift-Uebersetzer da ist), und
dass alle Wege, auf denen die Tafel verschwindet, durch ihn fuehren (am Quelltext gelesen).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from test_a1285_bericht_knopf import _Flaeche, _mappe, _Offen, browser, server_modul  # noqa: F401
from test_a1483_striche import PUNKTE, RUHT, _bilder, _klicke, _oeffne, _zeichne
from test_a1523_striche_bleiben import ANGEBOTE, WEG, ZEIGEN, _gespeichert

WURZEL = Path(__file__).resolve().parents[1]
KERN = WURZEL / "ipad" / "Visbox.swiftpm" / "Kern"
MAC = WURZEL / "ipad" / "VisboxMac" / "Sources" / "VisboxMac"


def _code(*teile: str) -> str:
    return "\n".join(z for z in MAC.joinpath(*teile).read_text(encoding="utf-8").splitlines()
                     if not z.strip().startswith("//"))


def _frage() -> str:
    """Die Frage der App, gestellt wie von ``callAsyncJavaScript``: Ein Fehler der Seite ist keine Antwort."""
    text = (KERN / "Schliessfrage.swift").read_text(encoding="utf-8")
    zeilen = re.search(r"static let skript = (.*?)\n\n", text, re.S).group(1)
    return "(async () => {" + "".join(re.findall(r'"([^"]*)"', zeilen)) + "})().catch(() => null)"


def _skript() -> str:
    """Dieselbe Frage, die Antwort als Ja oder Nein (oder nichts)."""
    return _frage() + ".then((a) => a && (a.tafel || a.mappen.length > 0))"


# ============================================================ 1 · die Antwort der Seite

@pytest.fixture
def dienst(server_modul, tmp_path, monkeypatch):  # noqa: F811
    ordner = _mappe(tmp_path)
    monkeypatch.setattr(server_modul, "ordner", str(ordner), raising=False)
    with _Flaeche(server_modul, ordner) as adresse:
        yield adresse


def test_die_seite_sagt_ob_striche_offen_sind(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        assert tab.werte(_skript()) is False
        _zeichne(tab)
        assert tab.werte(_skript()) is True
        _klicke(tab, "#skizzeAblegen")
        tab.warte_auf(f"{PUNKTE} === 0")
        assert tab.werte(_skript()) is False


def test_ohne_tafel_ist_nichts_offen_und_eine_aeltere_seite_weiss_es_nicht(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        tab.werte("globalThis.nichtAbgelegt = undefined; 0")
        assert tab.werte(_skript()) is None
        tab.werte("document.getElementById('tafel').remove(); 0")
        assert tab.werte(_skript()) is False


def _neu_geladen(tab) -> None:
    """Striche ziehen, dann laedt die Seite neu, wie es die App bei einer anderen Mappe am Mac tut."""
    _zeichne(tab)
    _gespeichert(tab)
    tab.werte("(onbeforeunload = null, setTimeout(() => location.reload(), 10), 1)")
    time.sleep(0.5)
    tab.warte_auf(f"{RUHT} && {ANGEBOTE} === 1", frist=20)


def test_ein_angebot_zaehlt_bis_es_abgelegt_oder_verworfen_ist(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        _neu_geladen(tab)
        name = tab.werte("mappenName(offenerOrdner)")
        assert tab.werte(_frage()) == {"tafel": False, "mappen": [name]}
        _klicke(tab, ZEIGEN)
        tab.warte_auf(f"{PUNKTE} > 0 && {ANGEBOTE} === 0")
        assert tab.werte(_frage()) == {"tafel": True, "mappen": []}
        _klicke(tab, "#skizzeAblegen")
        tab.warte_auf(f"{PUNKTE} === 0")
        _gespeichert(tab, 0)
        assert tab.werte(_skript()) is False
        _neu_geladen(tab)
        assert tab.werte(_skript()) is True
        _klicke(tab, WEG)
        tab.warte_auf(f"{ANGEBOTE} === 0")
        assert tab.werte(_skript()) is False


def test_ein_bild_in_anderer_groesse_leert_die_tafel_aber_nicht_die_antwort(  # noqa: F811
        browser, server_modul, tmp_path):
    from PIL import Image
    mappe = _mappe(tmp_path)
    with _Flaeche(server_modul, mappe) as adresse, _Offen(browser, adresse, 1024, 640) as tab:
        _zeichne(tab)
        _gespeichert(tab)
        datei = mappe / _bilder(mappe)[0]
        with Image.open(datei) as bild:
            breite, hoehe = bild.size
        Image.new("RGB", (breite * 2, hoehe * 2), "white").save(datei)
        # Ohne ``stand``: Mit ihm gälte das Bild als ausgetauscht, und die Striche wüchsen mit (A1485).
        tab.werte("document.getElementById('unterlagenbild').src = "
                  "tafel.unterlagenWeg.replace(/&stand=[^&]*/, '') + '&neu=1'")
        tab.warte_auf(f"{ANGEBOTE} === 1", frist=15)
        assert tab.werte(_frage()) == {"tafel": False, "mappen": [mappe.name]}


def test_striche_einer_anderen_mappe_zaehlen_auch_ohne_angebot(browser, server_modul, tmp_path):  # noqa: F811
    erste, zweite = _mappe(tmp_path), _mappe(tmp_path / "b", "Zweite")
    # In derselben Sekunde angelegt gälten beide als Kopien, und die Striche der ersten stünden zur Wahl (A1558).
    datei = zweite / "projekt.json"
    datei.write_text(json.dumps({**json.loads(datei.read_text(encoding="utf-8")),
                                 "angelegt": "2030-01-01T00:00:00Z"}), encoding="utf-8")
    with _Flaeche(server_modul, erste) as adresse, _Offen(browser, adresse, 1024, 640) as tab:
        _neu_geladen(tab)
        _oeffne(tab, zweite)
        tab.warte_auf(f"zielMappe() === {json.dumps(str(zweite))} && {RUHT} && {ANGEBOTE} === 0")
        vorher = _gespeichert(tab)
        assert tab.werte(_frage()) == {"tafel": False, "mappen": [erste.name]}
        _zeichne(tab)
        _gespeichert(tab, 2)
        assert tab.werte(_frage()) == {"tafel": True, "mappen": [erste.name]}
        assert vorher[0] in _gespeichert(tab, 2), "die Auskunft liest nur"


def test_ein_unlesbarer_speicher_heisst_nicht_nichts_offen(browser, dienst):  # noqa: F811
    with _Offen(browser, dienst, 1024, 640) as tab:
        tab.werte("indexedDB.open = () => { throw new Error('gesperrt'); }; 0")
        assert tab.werte(_skript()) is None
        _zeichne(tab)
        assert tab.werte(_frage()) == {"tafel": True, "mappen": []}


# ============================================================ 2 · der Waechter

ATTRAPPE = """
import Foundation
enum Flaechenwahl { case seite; var titel: String { "Visbox-Seite" } }
protocol NSWindowDelegate: AnyObject {
    func windowShouldClose(_ f: NSWindow) -> Bool
    func windowDidBecomeKey(_ n: Notification)
}
protocol NSApplicationDelegate: AnyObject {}
final class NSWindow { weak var delegate: NSWindowDelegate?; var zu = 0; func close() { zu += 1 } }
final class NSButton { var titel = ""; var keyEquivalent = "\\r"; var hasDestructiveAction = false }
final class NSApplication {
    enum TerminateReply { case terminateNow, terminateLater, terminateCancel }
    var antworten: [Bool] = []
    func reply(toApplicationShouldTerminate d: Bool) { antworten.append(d) }
    func activate() {}
}
let NSApp = NSApplication()
enum Druck { case alertFirstButtonReturn, alertSecondButtonReturn }
final class NSAlert {
    enum Stil { case warning }
    static var gezeigt: [NSAlert] = []
    static var druck = Druck.alertFirstButtonReturn
    static var solange: () -> Void = {}
    var alertStyle = Stil.warning, messageText = "", informativeText = "", knoepfe: [NSButton] = []
    func addButton(withTitle t: String) -> NSButton { let k = NSButton(); k.titel = t; knoepfe.append(k); return k }
    func runModal() -> Druck { NSAlert.gezeigt.append(self); NSAlert.solange(); return NSAlert.druck }
}
final class WKWebView {
    var antwort: Any?, schweigt = false, spaet: (() -> Void)?
    enum Welt { case page }
    struct Fehler: Error {}
    func callAsyncJavaScript(_ s: String, arguments: [String: Any], in rahmen: Int?, in welt: Welt,
                             completionHandler f: @escaping (Result<Any, Error>) -> Void) {
        precondition(s == Schliessfrage.skript)
        let a: Result<Any, Error> = antwort.map { .success($0) } ?? .failure(Fehler())
        if schweigt { spaet = { f(a) } } else { RunLoop.main.perform { f(a) } }
    }
}
"""

ABLAUF = """
import Foundation
func laufe(_ s: TimeInterval = 0.1) {
    let bis = Date().addingTimeInterval(s)
    while Date() < bis { _ = RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.02)) }
}
func pruefe(_ ja: Bool, _ was: String) { print(ja ? "gut" : "SCHLECHT", was) }
final class Vorher: NSObject, NSWindowDelegate {
    var darf = true, geholt = 0
    func windowShouldClose(_ f: NSWindow) -> Bool { darf }
    func windowDidBecomeKey(_ n: Notification) { geholt += 1 }
}
let w = Schliesswaechter.gemeinsam, schluss = Schlusswache(), fenster = NSWindow(), vorher = Vorher(), seite = WKWebView()
fenster.delegate = vorher
Fensterwache.haengeAn(fenster); Fensterwache.haengeAn(fenster)
let wache = fenster.delegate!
func wieder() { wache.windowDidBecomeKey(Notification(name: Notification.Name("k"))) }
func fragen() -> Int { NSAlert.gezeigt.count }
func sagt(_ tafel: Bool, _ mappen: [String] = []) -> Any { ["tafel": tafel, "mappen": mappen] as [String: Any] }

pruefe(wache.windowShouldClose(fenster) && schluss.applicationShouldTerminate(NSApp) == .terminateNow, "ohne Seite sofort")
w.seite = seite; seite.antwort = sagt(false)
pruefe(!wache.windowShouldClose(fenster), "erst nachsehen"); laufe()
pruefe(fenster.zu == 1 && fragen() == 0, "nichts offen: zu ohne Frage")
pruefe(schluss.applicationShouldTerminate(NSApp) == .terminateNow, "danach endet die App ohne zweites Nachsehen")
wieder(); pruefe(vorher.geholt == 1, "der bisherige Empfaenger hoert weiter")
pruefe(schluss.applicationShouldTerminate(NSApp) == .terminateLater, "beenden wartet"); laufe()
pruefe(NSApp.antworten == [true] && fragen() == 0, "nichts offen: endet ohne Frage"); wieder()

seite.antwort = sagt(true)
_ = wache.windowShouldClose(fenster); laufe()
pruefe(fragen() == 1 && fenster.zu == 1, "offen: gefragt, zurueck, Fenster bleibt")
let k = NSAlert.gezeigt[0].knoepfe
pruefe(k.map(\\.titel) == ["Zurück zur Skizze", "Verwerfen"] && k.map(\\.keyEquivalent) == ["\\u{1b}", ""], "Escape heisst zurueck")
_ = schluss.applicationShouldTerminate(NSApp); laufe()
pruefe(fragen() == 2 && NSApp.antworten == [true, false], "beenden: gefragt, zurueck, App bleibt")
var weiter: [Bool] = []
w.frage { weiter.append($0) }; Schliesswaechter.nachFrage { weiter.append(true) }; laufe()
pruefe(fragen() == 3 && weiter == [false], "zur Startansicht: gefragt, zurueck")

NSAlert.druck = .alertSecondButtonReturn
w.frage { weiter.append($0) }; laufe()
pruefe(weiter == [false, true] && !w.verworfen, "Startansicht: verworfen gilt nur fuer diesen Weg")
NSAlert.solange = { w.frage { weiter.append($0) } }
_ = wache.windowShouldClose(fenster); laufe()
NSAlert.solange = {}
pruefe(weiter == [false, true, false] && fragen() == 5, "nie zwei Fragen zugleich")
pruefe(fenster.zu == 2 && schluss.applicationShouldTerminate(NSApp) == .terminateNow, "verworfen: zu, und die App endet ohne zweite Frage")
wieder(); vorher.darf = false
pruefe(!wache.windowShouldClose(fenster), "das Nein des bisherigen Empfaengers gilt"); laufe()
pruefe(fragen() == 5, "und dann wird nicht gefragt"); vorher.darf = true

NSAlert.druck = .alertFirstButtonReturn
seite.antwort = nil
w.frage { weiter.append($0) }; laufe()
pruefe(fragen() == 6 && weiter.last == false, "eine Antwort ohne Ja oder Nein: gefragt")
seite.antwort = sagt(false, ["Turm"])
w.frage { weiter.append($0) }; laufe()
pruefe(fragen() == 7 && NSAlert.gezeigt.last!.messageText.contains("«Turm»"), "nur aufbewahrt: gefragt, mit der Mappe")
seite.schweigt = true; seite.antwort = sagt(false)
let start = Date(); var gefragt: Double = 0
NSAlert.solange = { gefragt = Date().timeIntervalSince(start) }
_ = schluss.applicationShouldTerminate(NSApp); laufe(2.6)
pruefe(gefragt >= 1.9 && gefragt < 2.5 && NSAlert.gezeigt.last!.messageText.contains("antwortet"), "stumm: nach 2 Sekunden gefragt (\\(gefragt))")
seite.spaet!(); laufe()
pruefe(fragen() == 8 && NSApp.antworten == [true, false, false], "die spaete Antwort zaehlt nicht mehr")
"""


@pytest.mark.skipif(not shutil.which("swiftc"), reason="kein Swift-Uebersetzer")
def test_der_waechter_fragt_und_haelt_nie_fest(tmp_path):
    echt = (MAC / "Start" / "Schliesswaechter.swift").read_text(encoding="utf-8")
    # Ohne Objective-C gibt es keine freiwilligen Methoden und kein Weiterreichen.
    echt = re.sub(r"^import (AppKit|VisboxKern|WebKit)\n", "import Foundation\n", echt, flags=re.M)
    echt = re.sub(r"\n    override nonisolated func responds.*?\n    }\n\n    override nonisolated func "
                  r"forwardingTarget.*?\n    }\n", "\n", echt, count=1, flags=re.S)
    echt = echt.replace("@MainActor\n", "")              # der Ablauf laeuft ganz auf dem Hauptfaden
    echt = echt.replace("windowShouldClose?(", "windowShouldClose(").replace(
        "windowDidBecomeKey?(", "windowDidBecomeKey(")
    for name, text in {"waechter": echt, "attrappe": ATTRAPPE, "main": ABLAUF,
                       "frage": (KERN / "Schliessfrage.swift").read_text(encoding="utf-8")}.items():
        (tmp_path / f"{name}.swift").write_text(text, encoding="utf-8")
    bau = subprocess.run(["swiftc", "-swift-version", "5", "-o", "probe", *(p.name for p in tmp_path.glob("*.swift"))],
                         cwd=tmp_path, capture_output=True, text=True, timeout=300)
    assert bau.returncode == 0, bau.stderr[-3000:]
    lauf = subprocess.run([tmp_path / "probe"], capture_output=True, text=True, timeout=60)
    zeilen = lauf.stdout.splitlines()
    assert lauf.returncode == 0 and len(zeilen) == 20, lauf.stdout + lauf.stderr
    assert not [z for z in zeilen if not z.startswith("gut ")], lauf.stdout


# ============================================================ 3 · alle Wege fuehren hindurch

def test_fenster_und_beenden_gehen_durch_den_waechter():
    ansicht = _code("Start", "Arbeitsansicht.swift")
    assert "Fensterwache.haengeAn(ansicht.window)" in ansicht
    assert ansicht.count("Schliesswaechter.gemeinsam.seite = wahl == .seite ? ansicht : nil") == 2
    assert "@NSApplicationDelegateAdaptor(Schlusswache.self)" in _code("VisboxMacApp.swift")


def test_beide_knoepfe_ueber_der_seite_fragen_zuerst():
    ansicht = _code("Start", "Arbeitsansicht.swift")
    kopf = ansicht[ansicht.index("struct Seitenkopf: View"):]
    kopf = kopf[:kopf.index("var body")]
    assert "self.zurueckZuDenKnoten = { Schliesswaechter.nachFrage(zurueckZuDenKnoten) }" in kopf
    assert "self.zurueck = { Schliesswaechter.nachFrage(zurueck) }" in kopf


@pytest.mark.parametrize("datei, anfang", [("Fassungswaechter.swift", "func starteNeu()"),
                                           ("Umzug.swift", "static func zieheUndStarteNeu(")])
def test_vor_dem_neustart_wird_gefragt(datei, anfang):
    """Der Helfer beendet die App nach zehn Sekunden mit Gewalt: Die Frage steht davor."""
    code = _code("Aktualisieren", datei)
    teil = code[code.index(anfang):]
    assert teil.index("Schliesswaechter.gemeinsam.frage(endet: true)") < teil.index("helfer.run()")
    assert teil.index("Schliesswaechter.gemeinsam.verworfen = false") < teil.index("NSApp.terminate(nil)")


def test_der_speicher_bleibt_fluechtig():
    assert "einstellung.websiteDataStore = .nonPersistent()" in _code("Start", "Arbeitsansicht.swift")
