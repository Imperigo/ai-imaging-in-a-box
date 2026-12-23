import Foundation
import XCTest
import VisboxKern

/// Unter dem Bild steht, ab welcher Höhe die Augenhöhe zählt (A1624), wortgleich mit der Web-Seite und dem
/// PDF: Der Satz kommt fertig vom Server (`augenhoehe_satz`, A1597), die App rechnet nichts.
final class AugenhoeheTests: XCTestCase {

    private let satz = "Das Auge steht 1,70 m über dem Boden, gezählt ab dem Gelände am Standpunkt, Höhe -6,00 m."

    private func bild(_ mehr: String) throws -> Mappenbild {
        let text = #"{"bilder": [{"bild": "b.png", "zeichen": "bestanden", "score": 0.91"# + mehr + "}]}"
        return try XCTUnwrap(Mappenlage.lies(status: 200, daten: Data(text.utf8)).bilder?.first)
    }

    func testDerSatzKommtWoertlichVomServer() throws {
        let b = try bild(#", "augenhoehe_satz": ""# + satz + #"""#)
        XCTAssertEqual(b.augenhoeheSatz, satz)
        XCTAssertFalse(b.pruefzeichen(.pruefen).zeilen.joined().contains("Auge"), "eine Auskunft, kein Urteil")
        XCTAssertTrue(b.pruefzeichen(.pruefen).vorbehalte.isEmpty)
    }

    func testOhneFeldOderUnlesbarStehtNichts() throws {
        for mehr in ["", "null", #""""#, #""  ""#, "1.7", "true", #"["a"]"#, #"{"z": -6.0}"#] {
            let b = try bild(mehr.isEmpty ? "" : #", "augenhoehe_satz": "# + mehr)
            XCTAssertNil(b.augenhoeheSatz, mehr)
            XCTAssertEqual(b.bild, "b.png", "das Bild bleibt lesbar: \(mehr)")
            XCTAssertEqual(b.score, 0.91)
        }
    }

    /// Die Ansicht baut nur Xcode. Hier steht, dass sie den Satz unverändert zeigt, unter dem Bild nach der
    /// Zeile zum Standpunkt wie die Seite, und zwar mit und ohne Vorher.
    func testDieBildansichtZeigtIhnNachDemStandpunkt() throws {
        // `Sources/` hat genau einen Eintrag, den Verweis auf den Kern. Der liegt im App-Paket.
        let quellen = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources")
        let kern = try XCTUnwrap(FileManager.default.contentsOfDirectory(at: quellen, includingPropertiesForKeys: nil)
            .first).resolvingSymlinksInPath()
        let ort = kern.deletingLastPathComponent().appendingPathComponent("Bilder/Bildansicht.swift")
        let text = try String(contentsOf: ort, encoding: .utf8)
        let mitte = try XCTUnwrap(text.components(separatedBy: "private var mitte: some View {").last?
            .components(separatedBy: "\n    }\n").first)
        XCTAssertEqual(mitte.components(separatedBy: "\n                standpunkt\n                augenhoehe\n").count, 3)
        let zeile = try XCTUnwrap(text.components(separatedBy: "private var augenhoehe: some View {").last?
            .components(separatedBy: "\n    }\n").first)
        XCTAssertTrue(zeile.contains("if let satz = aktuell.angaben.augenhoeheSatz {"))
        XCTAssertTrue(zeile.contains("Text(satz)"))
    }
}
