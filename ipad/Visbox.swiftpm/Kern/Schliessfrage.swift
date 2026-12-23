import Foundation

/// Die Frage der Mac-App, bevor nicht abgelegte Striche verloren gehen (A1536).
///
/// Die Tafel liegt auf der Visbox-Seite. Schliesst ein Browser sie, warnt er selbst; in der Mac-App
/// tut das niemand, und ihr Speicher ist fluechtig: Was nicht in der Mappe liegt, ist danach weg.
/// Darum fragt die App die Seite und, wenn noetig, den Menschen. Gespeichert wird dabei nichts.
public enum Schliessfrage {
    /// Was die Seite gesagt hat.
    public enum Auskunft: Equatable, Sendable {
        case offen
        case nichts
        /// Keine Antwort, oder eine, die nichts sagt (eine aeltere Seite, ein Fehler).
        case unklar
    }

    /// Wie lange die Seite Zeit hat. Danach fragt die App, ohne es zu wissen.
    public static let frist: TimeInterval = 2

    /// Die Frage an die Seite. Ohne Tafel (Fehlerseite, noch nichts geladen) ist nichts zu verlieren.
    public static let skript = "!document.getElementById('tafel') ? false : "
        + "typeof globalThis.stricheOffen === 'function' ? globalThis.stricheOffen() : null"

    public static func auskunft(_ antwort: Any?) -> Auskunft {
        guard let offen = antwort as? Bool else { return .unklar }
        return offen ? .offen : .nichts
    }

    /// Was der Mensch liest; `nil`, wenn nichts zu fragen ist.
    public static func text(_ auskunft: Auskunft) -> (titel: String, satz: String)? {
        switch auskunft {
        case .nichts:
            return nil
        case .offen:
            return ("Auf der Tafel sind Striche, die noch nicht in der Mappe liegen.",
                    "Gehst du weiter, sind sie weg.")
        case .unklar:
            return ("Die \(Flaechenwahl.seite.titel) antwortet gerade nicht.",
                    "Vielleicht sind dort Striche, die noch nicht in der Mappe liegen. Gehst du weiter, sind sie weg.")
        }
    }

    public static let zurueck = "Zurück zur Skizze"
    public static let verwerfen = "Verwerfen"
}
