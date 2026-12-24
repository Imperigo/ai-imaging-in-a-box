import Foundation
import XCTest
@testable import VisboxKern

/// A1635 «Lots Stand auch am Mac»: Unter jeder Antwort steht in der App dieselbe Zeile wie im Browser.
///
/// Der Heim-PC schickt mit der Antwort, was aus ihr wurde (A1632). Die App fuehrt die Zeile nach, wenn
/// der Architekt ueber eine Karte entscheidet, und reicht sie fertig an die Knotenansicht. Was der
/// Browser aus denselben Ereignissen macht, steht in `a1635-stand.json` (geschrieben von
/// `a1635-stand-am-mac.test.tsx` am echten Werkzeugsatz).
final class LotStandTests: XCTestCase {
    private static let wurzel = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

    /// Sucht die Datei in den Ordnern darunter, statt deren Namen zu nennen: Der steht nur in der Marke.
    private static func finde(_ datei: String, unter ort: String, tiefe: Int = 1) throws -> URL {
        var ordner = [wurzel.appendingPathComponent(ort)]
        for _ in 0..<tiefe {
            ordner = ordner.flatMap { (try? FileManager.default.contentsOfDirectory(at: $0, includingPropertiesForKeys: nil)) ?? [] }
        }
        return try XCTUnwrap(ordner.map { $0.appendingPathComponent(datei) }
            .first { FileManager.default.fileExists(atPath: $0.path) }, datei)
    }

    private func json(_ text: String) throws -> JSONWert { try JSONWert.lies(Data(text.utf8)) }

    /// Fragt und bekommt eine Antwort mit diesem Rumpf.
    private func gespraech(_ stand: JSONWert?) throws -> Assistentengespraech {
        var g = Assistentengespraech()
        XCTAssertNotNil(g.sende("Kamera tiefer."))
        var rumpf: [String: JSONWert] = ["antwort": .text("Erledigt.")]
        rumpf["stand"] = stand
        g.empfange(try Assistentenantwort.lies(status: 200, daten: try JSONWert.objekt(rumpf).daten()))
        return g
    }

    /// Was die Knotenansicht je Beitrag bekommt.
    private func anDieSeite(_ g: Assistentengespraech) -> [String?] {
        (Assistentenlage(gespraech: g, zeile: nil, gesperrt: nil).wert["beitraege"]?.alsListe ?? []).map { $0["stand"]?.alsText }
    }

    func testDieZeileIstWortgleichMitDemBrowser() throws {
        let datei = try Self.finde("test/fixtures/a1635-stand.json", unter: "kosmovis/apps")
        let faelle = try XCTUnwrap(try JSONWert.lies(Data(contentsOf: datei)).alsListe)
        XCTAssertGreaterThan(faelle.count, 10)
        for fall in faelle {
            let name = fall["name"]?.alsText ?? "?"
            let ereignisse = try (fall["ereignisse"]?.alsListe ?? []).map { try XCTUnwrap(Kiereignis($0), name) }
            var karten = Kileistenstand()
            // Die Karten liegen schon, wenn die Antwort kommt; entschieden wird danach.
            for case .karte(let k) in ereignisse { karten.nimm(.karte(k)) }
            var g = try gespraech(fall["stand"])
            g.fuehreNach(karten)
            XCTAssertEqual(anDieSeite(g), [nil, fall["stand"]?["satz"]?.alsText], name)
            for case .entschieden(let kennung, let ja, let ergebnis) in ereignisse {
                karten.nimm(.entschieden(kennung: kennung, angewendet: ja, ergebnis: ergebnis))
            }
            g.fuehreNach(karten)
            XCTAssertEqual(anDieSeite(g), [nil, fall["zeile"]?.alsText], name)
            XCTAssertEqual(g.beitraege.last?.zeile, fall["zeile"]?.alsText, name)
        }
    }

    func testOhneBekanntenStandStehtKeineZeile() throws {
        for roh in ["null", "7", "\"Nichts geändert\"", "{}", "{\"satz\":null}", "{\"satz\":\" \"}", "{\"satz\":\"Erledigt.\"}",
                    "{\"satz\":\"Vorschläge liegen bereit\"}", "[]"] {
            let g = try gespraech(try json(roh))
            XCTAssertEqual(g.beitraege.map(\.text), ["Kamera tiefer.", "Erledigt."], roh)
            XCTAssertEqual(anDieSeite(g), [nil, nil], roh)
        }
        var alt = try gespraech(nil)
        alt.fuehreNach(Kileistenstand())
        XCTAssertEqual(anDieSeite(alt), [nil, nil], "ein aelterer Heim-PC schickt das Feld nicht")
    }

    func testDieZeileUeberlebtDasNeuladenDerSeite() throws {
        let karte = Kikarte(kennung: "A-1", werkzeug: "vis_nodeSchieben", art: .aendern, urheber: .assistent,
                            zusammenfassung: "Kamera tiefer")
        var karten = Kileistenstand()
        karten.nimm(.karte(karte))
        var g = try gespraech(try json(#"{"satz":"Vorschlag liegt bereit","fest":"","karten":["A-1"]}"#))
        // Neu geladen: Die Karte liegt weiter, also bleibt die Zeile.
        karten.nimm(.weg(grund: "neu geladen"))
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Vorschlag liegt bereit")
        karten.nimm(.karte(karte))
        karten.nimm(.entschieden(kennung: "A-1", angewendet: true, ergebnis: Mcpergebnis(text: "ANGEWENDET")))
        karten.nimm(.weg(grund: "neu geladen"))
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Angewendet: Kamera tiefer")
        // Dieselbe Kennung in einem neuen Gespraech ist eine neue Karte.
        karten.nimm(.karte(karte))
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Vorschlag liegt bereit")
        // Bei geschlossener Knotenansicht abgelehnt (`Kizentrale.entscheide`), und von der Seite vergessen.
        karten.nimm(.entschieden(kennung: "A-1", angewendet: false, ergebnis: Kartenablage.abgelehnt))
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Nichts geändert · Vorschlag abgelehnt")
        karten.nimm(.karte(karte))
        karten.entferne("A-1")
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Nichts geändert · Vorschlag verworfen")
    }

    private func karte(_ kennung: String) -> Kikarte {
        Kikarte(kennung: kennung, werkzeug: "vis_nodeSchieben", art: .aendern, urheber: .assistent,
                zusammenfassung: "Kamera tiefer")
    }

    /// Beim Beenden gehen auch laengst entschiedene Karten noch einmal durch `entferne`.
    func testEinGemeldeterEntscheidBleibt() throws {
        var karten = Kileistenstand()
        karten.nimm(.karte(karte("A-1")))
        karten.nimm(.entschieden(kennung: "A-1", angewendet: true, ergebnis: Mcpergebnis(text: "ANGEWENDET")))
        karten.entferne("A-1")
        var g = try gespraech(try json(#"{"satz":"Vorschlag liegt bereit","fest":"","karten":["A-1"]}"#))
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Angewendet: Kamera tiefer")
    }

    func testNachEinemMappenwechselLiegtHierNichtsBereit() throws {
        let haus = Kartenmappe(schluessel: "haus", name: "Haus"), hof = Kartenmappe(schluessel: "hof", name: "Hof")
        var karten = Kileistenstand()
        var ablage = Kartenablage()
        func offen(_ m: Kartenmappe) {
            karten.mappeOffen(hier: ablage.eintraege.filter { $0.mappe == m }.map(\.karte.kennung))
        }
        karten.nimm(.karte(karte("A-1")))
        ablage.lege(karte("A-1"), mappe: haus)
        var g = try gespraech(try json(#"{"satz":"Vorschlag liegt bereit","fest":"","karten":["A-1"]}"#))
        offen(haus)
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Vorschlag liegt bereit", "neu geladen, dieselbe Mappe")
        offen(hof)
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Nichts geändert · Vorschlag verworfen")
        XCTAssertEqual(karten.karten.map(\.kennung), ["A-1"], "die Karte selbst bleibt")
        // Eine Karte der neuen Mappe liegt bereit.
        karten.nimm(.karte(karte("A-2")))
        ablage.lege(karte("A-2"), mappe: hof)
        XCTAssertNil(karten.ausgang("A-2"))
        // Zurueck in ihrer Mappe liegt die erste wieder bereit.
        offen(haus)
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Vorschlag liegt bereit")
        XCTAssertEqual(karten.ausgang("A-2"), .verworfen)
        // Dort abgelehnt bleibt abgelehnt.
        karten.nimm(.entschieden(kennung: "A-1", angewendet: false, ergebnis: Kartenablage.abgelehnt))
        offen(hof)
        g.fuehreNach(karten)
        XCTAssertEqual(g.beitraege.last?.zeile, "Nichts geändert · Vorschlag abgelehnt")
        // Legt die offene Mappe eine Karte mit einer schon bekannten Kennung, liegt sie bereit.
        karten.nimm(.karte(karte("A-1")))
        karten.mappeOffen(hier: [])
        XCTAssertEqual(karten.ausgang("A-1"), .verworfen)
        karten.nimm(.karte(karte("A-1")))
        XCTAssertNil(karten.ausgang("A-1"))
    }

    /// A1675: Zwei Mappen am Heim-PC sind fuer die App dieselbe. Ob eine Karte passt, sagt erst die Seite.
    func testZweiMappenAmHeimPC() throws {
        var karten = Kileistenstand()
        var ablage = Kartenablage()
        var g = try gespraech(try json(#"{"satz":"Vorschlag liegt bereit","fest":"","karten":["A-1"]}"#))
        func zeile() -> String? {
            g.fuehreNach(karten)
            return g.beitraege.last?.zeile
        }
        let vorschlag = try XCTUnwrap(Kikarte(try json(
            #"{"kennung":"A-1","werkzeug":"vis_nodeSchieben","art":"aendern","urheber":"assistent","zusammenfassung":"Kamera tiefer","mappe":"Haus"}"#)))
        func lege() {
            karten.nimm(.karte(vorschlag))
            ablage.lege(vorschlag, mappe: .amHeimPC)
        }
        /// Wie `Flaechenlotse.lade` und danach `Kizentrale.gibKartenZurueck`.
        func lade(_ mappe: String) throws {
            karten.nimm(.weg(grund: "neu geladen"))
            ablage.seiteWeg()
            karten.mappeOffen(hier: ablage.eintraege.filter { $0.mappe == .amHeimPC }.map(\.karte.kennung))
            guard let text = ablage.uebergabeText(.amHeimPC) else { return }
            let passt = try XCTUnwrap(try json(text).alsListe?.first?["mappe"]?.alsText) == mappe
            if passt { lege() }
            let satz = passt ? "Kamera tiefer"
                : "FEHLER: Der Vorschlag gehört zur Mappe «Haus», offen ist «\(mappe)» — nichts wurde vorgeschlagen."
            karten.passtNicht(ablage.nimmWiedergabe(try json(#"[{"kennung":"A-1","liegt":\#(passt),"text":"\#(satz)"}]"#)))
        }
        lege()
        XCTAssertEqual(zeile(), "Vorschlag liegt bereit")
        try lade("Haus")
        XCTAssertEqual(zeile(), "Vorschlag liegt bereit", "neu geladen, dieselbe Mappe")
        try lade("Hof")
        XCTAssertEqual(zeile(), "Nichts geändert · Vorschlag verworfen", "wie eine Karte aus einer anderen Mappe am Mac")
        XCTAssertEqual(karten.karten.map(\.kennung), ["A-1"], "die Karte selbst bleibt")
        // Waehrend die Seite neu laedt, verspricht die Zeile nichts, was noch niemand geprueft hat.
        karten.nimm(.weg(grund: "neu geladen"))
        karten.mappeOffen(hier: ["A-1"])
        XCTAssertEqual(zeile(), "Nichts geändert · Vorschlag verworfen")
        try lade("Haus")
        XCTAssertEqual(zeile(), "Vorschlag liegt bereit", "zurueck in ihrer Mappe")
        XCTAssertEqual(ablage.entscheide("A-1", ja: true, mappe: .amHeimPC, seiteOffen: true), .anDieSeite, "und anwendbar")
        // Angewendet bleibt angewendet, was die Seite danach auch sagt.
        karten.nimm(.entschieden(kennung: "A-1", angewendet: true, ergebnis: Mcpergebnis(text: "ANGEWENDET")))
        ablage.entferne("A-1")
        for mappe in ["Hof", "Haus"] {
            try lade(mappe)
            karten.passtNicht(["A-1"])
            XCTAssertEqual(zeile(), "Angewendet: Kamera tiefer", mappe)
        }
    }

    /// Was der Heim-PC an diesen Saetzen erkennt (`tests/test_a1635_werkzeuge_am_mac.py`).
    func testDieSaetzeVonLaufAbbrechen() throws {
        func satz(_ stand: String) -> String {
            Macwerkzeuge.abbrechenErgebnis(status: 200, daten: Data(#"{"status":"\#(stand)"}"#.utf8), jobId: "j-1").text
        }
        XCTAssertTrue(satz("cancelled").hasPrefix("Lauf j-1 abgebrochen "))
        XCTAssertTrue(satz("done").hasPrefix("Lauf j-1 war schon beendet (done)"))
        XCTAssertTrue(Macwerkzeuge.ohneHeim.text.hasSuffix("Nichts wurde ausgeführt."))
        XCTAssertTrue(Macwerkzeuge.ungueltig("jobId").text.hasSuffix("nichts wurde ausgeführt."))
    }

    func testDieZeileGehtNichtAnDasModell() throws {
        var g = try gespraech(try json(#"{"satz":"Nichts geändert","fest":"","karten":[]}"#))
        let bitte = try XCTUnwrap(g.sende("Und jetzt?"))
        let rumpf = String(decoding: try XCTUnwrap(try Anfragen.assistent(bitte, anmeldung: nil).rumpf), as: UTF8.self)
        XCTAssertTrue(rumpf.contains("Erledigt."))
        XCTAssertFalse(rumpf.contains("Nichts geändert"), rumpf)
    }

    /// Die Ansichten lassen sich unter Linux nicht uebersetzen; geprueft ist ihr Quelltext.
    func testDieMacAppFuehrtNachUndZeigt() throws {
        let datei = try Self.finde("Assistent/Assistentenleiste.swift", unter: "ipad", tiefe: 3)
        let leiste = try String(contentsOf: datei, encoding: .utf8)
        XCTAssertTrue(leiste.contains("zentrale.$stand.sink { [weak self] neu in self?.fuehreNach(neu) }"))
        XCTAssertTrue(leiste.contains("fuehreNach(zentrale.stand)"))
        XCTAssertTrue(leiste.contains("if let zeile = beitrag.zeile {\n                Text(zeile)"))
        let zentrale = try String(contentsOf: datei.deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Claude/Kizentrale.swift"), encoding: .utf8)
        XCTAssertTrue(zentrale.contains("stand.nimm(.entschieden(kennung: kennung, angewendet: false, ergebnis: antwort))"))
        XCTAssertTrue(zentrale.contains("stand.mappeOffen(hier: ablage.eintraege.filter { $0.mappe == mappe }"))
    }
}
