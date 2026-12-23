import XCTest
import VisboxKern

/// A1536: Die Mac-App fragt, bevor nicht abgelegte Striche verloren gehen.
final class SchliessfrageTests: XCTestCase {
    func testDieAntwortDerSeite() {
        XCTAssertEqual(Schliessfrage.auskunft(true), .offen)
        XCTAssertEqual(Schliessfrage.auskunft(false), .nichts)
    }

    /// Schweigen, Fehler und Unverstandenes heissen nie «nichts offen».
    func testImZweifelUnklar() {
        XCTAssertEqual(Schliessfrage.auskunft(nil), .unklar)
        XCTAssertEqual(Schliessfrage.auskunft(NSNull()), .unklar)
        XCTAssertEqual(Schliessfrage.auskunft("false"), .unklar)
    }

    func testGefragtWirdNurWennEtwasVerlorenGehenKann() {
        XCTAssertNil(Schliessfrage.text(.nichts))
        XCTAssertNotNil(Schliessfrage.text(.offen))
        XCTAssertNotNil(Schliessfrage.text(.unklar))
        XCTAssertNotEqual(Schliessfrage.text(.offen)?.titel, Schliessfrage.text(.unklar)?.titel)
    }

    func testDieFristUndDieKnoepfe() {
        XCTAssertEqual(Schliessfrage.frist, 2)
        XCTAssertEqual(Schliessfrage.zurueck, "Zurück zur Skizze")
        XCTAssertEqual(Schliessfrage.verwerfen, "Verwerfen")
    }
}
