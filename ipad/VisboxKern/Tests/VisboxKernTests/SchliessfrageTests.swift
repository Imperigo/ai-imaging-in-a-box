import XCTest
import VisboxKern

/// A1536: Die Mac-App fragt, bevor nicht abgelegte Striche verloren gehen.
final class SchliessfrageTests: XCTestCase {
    func testDieAntwortDerSeite() {
        func antwort(_ tafel: Bool, _ mappen: [String]) -> Schliessfrage.Auskunft {
            Schliessfrage.auskunft(["tafel": tafel, "mappen": mappen] as [String: Any])
        }
        XCTAssertEqual(antwort(false, []), .nichts)
        XCTAssertEqual(antwort(true, []), .offen(tafel: true, mappen: []))
        XCTAssertEqual(antwort(false, ["Turm"]), .offen(tafel: false, mappen: ["Turm"]))
        XCTAssertEqual(antwort(true, ["Turm"]), .offen(tafel: true, mappen: ["Turm"]))
    }

    /// Schweigen, Fehler und Unverstandenes heissen nie «nichts offen».
    func testImZweifelUnklar() {
        XCTAssertEqual(Schliessfrage.auskunft(nil), .unklar)
        XCTAssertEqual(Schliessfrage.auskunft(NSNull()), .unklar)
        XCTAssertEqual(Schliessfrage.auskunft("false"), .unklar)
        XCTAssertEqual(Schliessfrage.auskunft(false), .unklar)
        XCTAssertEqual(Schliessfrage.auskunft(["tafel": false] as [String: Any]), .unklar)
        XCTAssertEqual(Schliessfrage.auskunft(["mappen": [String]()] as [String: Any]), .unklar)
    }

    func testGefragtWirdNurWennEtwasVerlorenGehenKann() {
        XCTAssertNil(Schliessfrage.text(.nichts))
        XCTAssertNotNil(Schliessfrage.text(.offen(tafel: true, mappen: [])))
        XCTAssertNotNil(Schliessfrage.text(.unklar))
        XCTAssertNotEqual(Schliessfrage.text(.offen(tafel: true, mappen: []))?.titel, Schliessfrage.text(.unklar)?.titel)
    }

    /// Der Satz nennt die Tafel nur, wenn dort etwas ist, und sonst die Mappen.
    func testDerSatzSagtWoDieStricheSind() {
        func satz(_ tafel: Bool, _ mappen: [String]) -> (titel: String, satz: String) {
            Schliessfrage.text(.offen(tafel: tafel, mappen: mappen))!
        }
        XCTAssertEqual(satz(true, []).titel, "Auf der Tafel sind Striche, die noch nicht in der Mappe liegen.")
        XCTAssertEqual(satz(true, []).satz, "Gehst du weiter, sind sie weg.")
        XCTAssertEqual(satz(false, ["Turm"]).titel, "Es gibt noch nicht abgelegte Striche in der Mappe «Turm».")
        XCTAssertFalse(satz(false, ["Turm"]).titel.contains("Tafel"))
        XCTAssertEqual(satz(false, ["Turm", "Hof", "Bad"]).titel,
                       "Es gibt noch nicht abgelegte Striche in den Mappen «Turm», «Hof» und «Bad».")
        XCTAssertEqual(satz(true, ["Turm", "Hof"]).satz,
                       "Weitere nicht abgelegte Striche gibt es in den Mappen «Turm» und «Hof». Gehst du weiter, sind alle weg.")
    }

    func testDieFristUndDieKnoepfe() {
        XCTAssertEqual(Schliessfrage.frist, 2)
        XCTAssertEqual(Schliessfrage.zurueck, "Zurück zur Skizze")
        XCTAssertEqual(Schliessfrage.verwerfen, "Verwerfen")
    }
}
