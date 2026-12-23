import Foundation

/// Die Frage der Mac-App, bevor nicht abgelegte Striche verloren gehen (A1536).
///
/// Die Tafel liegt auf der Visbox-Seite. Schliesst ein Browser sie, warnt er selbst; in der Mac-App
/// tut das niemand, und ihr Speicher ist fluechtig: Was nicht in der Mappe liegt, ist danach weg.
/// Darum fragt die App die Seite und, wenn noetig, den Menschen. Gespeichert wird dabei nichts.
public enum Schliessfrage {
    /// Was die Seite gesagt hat.
    public enum Auskunft: Equatable, Sendable {
        /// Striche auf der Tafel, und die Mappen, zu denen die Seite noch welche aufbewahrt.
        case offen(tafel: Bool, mappen: [String])
        case nichts
        /// Keine Antwort, oder eine, die nichts sagt (eine aeltere Seite, ein Fehler).
        case unklar
    }

    /// Wie lange die Seite Zeit hat. Danach fragt die App, ohne es zu wissen.
    public static let frist: TimeInterval = 2

    /// Die Frage an die Seite, ein Rumpf fuer `callAsyncJavaScript`: Die Seite sieht in ihrem Speicher
    /// nach, und das dauert. Ohne Tafel (Fehlerseite, noch nichts geladen) ist nichts zu verlieren.
    public static let skript = "if (!document.getElementById('tafel')) return {tafel: false, mappen: []}; "
        + "return typeof globalThis.nichtAbgelegt === 'function' ? await globalThis.nichtAbgelegt() : null;"

    public static func auskunft(_ antwort: Any?) -> Auskunft {
        guard let antwort = antwort as? [String: Any], let tafel = antwort["tafel"] as? Bool,
              let mappen = antwort["mappen"] as? [String] else { return .unklar }
        return tafel || !mappen.isEmpty ? .offen(tafel: tafel, mappen: mappen) : .nichts
    }

    /// Was der Mensch liest; `nil`, wenn nichts zu fragen ist.
    public static func text(_ auskunft: Auskunft) -> (titel: String, satz: String)? {
        switch auskunft {
        case .nichts:
            return nil
        case .offen(true, let mappen):
            return ("Auf der Tafel sind Striche, die noch nicht in der Mappe liegen.",
                    mappen.isEmpty ? "Gehst du weiter, sind sie weg."
                        : "Weitere nicht abgelegte Striche gibt es in \(aufzaehlung(mappen)). Gehst du weiter, sind alle weg.")
        case .offen(false, let mappen):
            return ("Es gibt noch nicht abgelegte Striche in \(aufzaehlung(mappen)).",
                    "Öffnest du die Mappe auf der \(Flaechenwahl.seite.titel), kannst du sie unter der Tafel wieder anzeigen. "
                        + "Gehst du weiter, sind sie weg.")
        case .unklar:
            return ("Die \(Flaechenwahl.seite.titel) antwortet gerade nicht.",
                    "Vielleicht sind dort Striche, die noch nicht in der Mappe liegen. Gehst du weiter, sind sie weg.")
        }
    }

    /// «A», «B» und «C»
    private static func aufzaehlung(_ mappen: [String]) -> String {
        let namen = mappen.map { "«\($0)»" }
        guard let letzter = namen.last, namen.count > 1 else { return "der Mappe " + namen.joined() }
        return "den Mappen " + namen.dropLast().joined(separator: ", ") + " und " + letzter
    }

    public static let zurueck = "Zurück zur Skizze"
    public static let verwerfen = "Verwerfen"
}
