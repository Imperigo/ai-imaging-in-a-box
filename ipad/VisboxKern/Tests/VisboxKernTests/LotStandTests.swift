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
    }
}
