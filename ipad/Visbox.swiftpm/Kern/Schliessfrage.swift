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
    /// nach, und das dauert. Fehlt die Tafel, zaehlt der Speicher allein (A1585): Die Knotenansicht des
    /// Heim-PC, seine Koppelseite und seine Fehlerseiten teilen ihn mit der Visbox-Seite. Angelegt wird
    /// er dabei nie: Leer angelegt naehme er spaeter keinen Strich mehr an. `mappen: null` heisst: Diese
    /// Seite kommt nicht vom Heim-PC und sieht den Speicher nicht. Den Namen des Speichers vergibt die
    /// Seite (`imSpeicher`), hier steht nur sein Ende.
    public static let skript = "if (!document.getElementById('tafel')) { "
        + "if (!location.protocol.startsWith('http')) return {tafel: false, mappen: null}; "
        + "const speicher = (await indexedDB.databases()).find((d) => d.name.endsWith('-skizzen')); "
        + "const alle = !speicher ? [] : await new Promise((ja, nein) => { const auf = indexedDB.open(speicher.name); "
        + "auf.onupgradeneeded = () => auf.transaction.abort(); auf.onerror = () => nein(auf.error); "
        + "auf.onsuccess = () => { const db = auf.result; try { "
        + "const frage = db.transaction('striche').objectStore('striche').getAll(); "
        + "frage.onsuccess = () => { db.close(); ja(frage.result); }; "
        + "frage.onerror = () => { db.close(); nein(frage.error); }; "
        + "} catch (f) { db.close(); nein(f); } }; }); "
        + "return {tafel: false, mappen: [...new Set(alle.map((e) => "
        + "String(e.mappe).split(/[/\\\\]/).filter(Boolean).pop() || String(e.mappe)))]}; } "
        + "return typeof globalThis.nichtAbgelegt === 'function' ? await globalThis.nichtAbgelegt() : null;"

    /// Dieselbe Frage vor dem Wechsel zu den Knoten (A1585): Der Speicher bleibt dabei, die Tafel nicht.
    /// Darum legt die Seite sie zuerst dorthin. `tafel` heisst hier: Das ist nicht gelungen.
    /// Legt die Seite gerade ab, wartet sie zuerst darauf, hoechstens 1,2 Sekunden: Sonst boete sie
    /// spaeter Striche an, die schon in der Mappe liegen. Woran sie es zeigt, ist der Satz im Kopf.
    public static let wechselskript = "const satz = document.getElementById('stand'), ende = Date.now() + 1200; "
        + "while (satz && /^legt ab/.test(satz.textContent) && Date.now() < ende) await new Promise((f) => setTimeout(f, 20)); "
        + "const a = await (async () => { " + skript + " })(); "
        + "if (!a || !a.tafel) return a; "
        + "while (zwischen.schreibt) await new Promise((f) => setTimeout(f, 20)); "
        + "if (!(await zwischenstandSichern())) return a; "
        + "return {tafel: false, mappen: [...new Set([...a.mappen, mappenName(offenerOrdner)])]};"

    /// `gemerkt` gilt, wenn die gezeigte Seite nicht vom Heim-PC kommt und den Speicher darum nicht sieht.
    public static func auskunft(_ antwort: Any?, gemerkt: Auskunft = .nichts) -> Auskunft {
        guard let antwort = antwort as? [String: Any], let tafel = antwort["tafel"] as? Bool else { return .unklar }
        if !tafel, antwort["mappen"] is NSNull { return gemerkt }
        guard let mappen = antwort["mappen"] as? [String] else { return .unklar }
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

    /// Vor dem Wechsel zu den Knoten; `nil`, wenn dabei nichts verloren gehen kann. Was aufbewahrt ist,
    /// bleibt es, darum wird hier nichts verworfen und danach nicht gefragt.
    public static func wechseltext(_ auskunft: Auskunft) -> (titel: String, satz: String)? {
        switch auskunft {
        case .offen(true, _):
            return ("Die Striche auf der Tafel liessen sich nicht aufbewahren.",
                    "Lege sie zuerst in die Mappe. Gehst du jetzt zu den Knoten, sind sie wahrscheinlich weg.")
        case .unklar:
            return ("Die \(Flaechenwahl.seite.titel) antwortet gerade nicht.",
                    "Vielleicht sind dort Striche, die noch nicht in der Mappe liegen. Gehst du zu den Knoten, "
                        + "sind sie vielleicht weg.")
        case .offen(false, _), .nichts:
            return nil
        }
    }

    /// Solange die Knoten gezeigt werden und die Seite niemand fragen kann.
    public static func textBeiDenKnoten(_ auskunft: Auskunft) -> (titel: String, satz: String)? {
        guard auskunft == .unklar else { return text(auskunft) }
        return ("Vielleicht gibt es noch nicht abgelegte Striche.",
                "Ob auf der \(Flaechenwahl.seite.titel) noch welche liegen, liess sich nicht feststellen. "
                    + "Gehst du weiter, sind sie weg.")
    }

    public static let abbrechen = "Abbrechen"
    public static let trotzdem = "Trotzdem zu den Knoten"
}
