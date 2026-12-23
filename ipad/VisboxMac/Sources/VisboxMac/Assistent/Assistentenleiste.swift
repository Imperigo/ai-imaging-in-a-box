import Combine
import Foundation
import SwiftUI
// DER KERN KOMMT JE NACH AUFBAU DES PAKETS ALS MODUL ODER MITUEBERSETZT (Plan v0.1.7,
// Strom A). Diese Datei soll in beiden Faellen bauen; im Kern selbst ist `canImport`
// verboten (`tests/test_ipad_geruest.py`), hier nicht.
#if canImport(VisboxKern)
import VisboxKern
#endif

// DIE SEITENLEISTE DES ASSISTENTEN — Blatt 14, gezeichnet nach der Entwurfsflaeche.
//
// SEIT S3 (Plan UI-Gleichheit, 20.10.2026) NUR NOCH AUF DER VISBOX-SEITE: In der Knotenansicht steht
// die Kugel des Assistenten mit ihrem Gespraechsfeld in der Seite (wortgleich aus KosmoOrbit, Name
// «Assistent»). Das Gespraech fuehrt weiter DIESES Modell (`Assistentenmodell`, von der
// `Arbeitsansicht` gehalten) — die Seite bekommt seine Lage ueber die Bruecke «visboxWirt»
// (`Assistentenlage` im Kern) und schickt ihre Wuensche zurueck (`frageVonSeite`, `aendernVonSeite`).
//
// Rechts am Fenster: oben der KI-Teil (`Kileiste`, Blatt 30 Feld 1: Claude, Assistent mit
// Modell, Selbständigkeit, Tätigkeit, Karten von Claude und Assistent), das Gespraech, darunter die violett
// gerahmte Karte «Vorschlag:» mit «Anwenden · Ablehnen · Ändern», gestrichelt die Grenzen,
// unten das Eingabefeld. OHNE RECHNER («Visbox eigenstaendig», Schritt 2, Entscheid 103b)
// steht statt des Felds der Satz der Sperre (`Leitungsschalter.sperre`), und nichts geht
// hinaus — ein Satz statt eines Fehlers. Was sie zeigt und wann, entscheidet der Kern
// (`Assistentengespraech`, `Assistentenkarte`, `Assistentenzeile`); hier wird nur
// gezeichnet und gesendet.
//
// **Unuebersetzt** (Linux hat kein SwiftUI): geschrieben gegen macOS 14. Die Stellen, an
// denen das am Mac zuerst zu pruefen ist, stehen im Bericht an Claude.

// ==================================================================== der Anschluss

/// Wohin die Leiste fragt: die Adresse des Visbox-Servers und die Anmeldung. Der Mac
/// spricht **nur** mit dem Visbox-Server, nie direkt mit Ollama (Plan v0.1.7, D2).
///
/// Gesendet wird über eine `URLSession`, die von aussen kommt — so kann die App dieselbe
/// Sitzung einsetzen wie für die anderen Wege (etwa mit eigener Prüfung des Zertifikats).
/// Die Vorgabe ist **flüchtig** wie die der Heimleitung, nicht `URLSession.shared`
/// (Durchsicht 01.10.2026, N2).
struct AssistentAnschluss: @unchecked Sendable {
    let basis: URL
    let anmeldung: Anmeldung?
    var sitzung: URLSession = AssistentAnschluss.fluechtig

    /// Eine Frage an den Assistenten darf dauern: Der Kern wartet bis zu 300 s auf Ollama.
    static let frist: TimeInterval = 330

    /// FLUECHTIG, wie `Heimleitung`: nichts zwischenspeichern, keine Kekse, nichts auf der
    /// Platte. `URLSession.shared` legte Antworten — das Gespräch, die Vorschläge — in den
    /// Zwischenspeicher auf der Platte und nähme Kekse an; beides hat auf einem Vorführ-Mac
    /// nichts zu suchen. Eine Sitzung für alle Leisten, angelegt beim ersten Gebrauch.
    static let fluechtig: URLSession = {
        let art = URLSessionConfiguration.ephemeral
        art.urlCache = nil
        art.requestCachePolicy = .reloadIgnoringLocalCacheData
        art.httpShouldSetCookies = false
        art.httpCookieAcceptPolicy = .never
        // DIE FRIST DER ANFRAGE GILT (`schicke` setzt sie); die der Sitzung darf ihr nicht
        // zuvorkommen — ihre Vorgabe ist 60 s, eine Antwort des Modells dauert länger.
        art.timeoutIntervalForRequest = frist
        // DASSELBE ZERTIFIKAT WIE UEBERALL (Entscheid 83b, `Heimvertrauen`).
        return URLSession(configuration: art, delegate: Heimvertrauenslotse.gemeinsam,
                          delegateQueue: nil)
    }()

    func schicke(_ anfrage: Anfrage) async throws -> (status: Int, daten: Data) {
        guard let url = anfrage.adresse(basis: basis) else { throw URLError(.badURL) }
        var r = URLRequest(url: url)
        r.httpMethod = anfrage.methode.rawValue
        for (name, wert) in anfrage.kopfzeilen { r.setValue(wert, forHTTPHeaderField: name) }
        r.httpBody = anfrage.rumpf
        r.timeoutInterval = Self.frist
        let (daten, antwort) = try await sitzung.data(for: r)
        return ((antwort as? HTTPURLResponse)?.statusCode ?? 0, daten)
    }
}

// =========================================================================== das Modell

@MainActor
final class Assistentenmodell: ObservableObject {
    @Published private(set) var gespraech = Assistentengespraech()
    @Published private(set) var zeile: Assistentenzeile?
    @Published var eingabe = ""
    /// Was das Eingabefeld der Knotenansicht zeigen soll — mit laufender Nummer (S3): nach dem
    /// Senden leer, eine zurueckgelegte Nachricht, der Text von «Ändern».
    @Published private(set) var seitenfeld: Assistentenlage.Feld?

    let anschluss: AssistentAnschluss
    let ordner: String?
    private var kartenwache: AnyCancellable?
    /// Stufe 5 (KI-Bedienung, 21.10.2026): woher die Werkzeugliste kommt und wo die Schritte laufen —
    /// dieselbe Zentrale wie fuer Claude.
    var zentrale: Kizentrale { .gemeinsam }

    /// Wie oft der Stand nachgesehen wird — **gesetzt**: oft genug, dass die Eingabe nach
    /// einem Bild bald wieder steht, selten genug, dass die Startzeile nicht drängelt.
    static let standAlle: UInt64 = 10_000_000_000

    init(anschluss: AssistentAnschluss, ordner: String?) {
        self.anschluss = anschluss
        self.ordner = ordner
        // UEBER EINE KARTE IST ENTSCHIEDEN: die Zeilen unter den Antworten nachfuehren (A1635).
        kartenwache = zentrale.$stand.sink { [weak self] neu in self?.fuehreNach(neu) }
    }

    /// Nur, wenn sich eine Zeile aendert: Der Stand der KI-Leiste wechselt bei jeder Taetigkeit.
    private func fuehreNach(_ karten: Kileistenstand) {
        var neu = gespraech
        neu.fuehreNach(karten)
        if neu != gespraech { gespraech = neu }
    }

    func wacheUeberStand() async {
        while !Task.isCancelled {
            await pruefeStand()
            try? await Task.sleep(nanoseconds: Self.standAlle)
        }
    }

    func pruefeStand() async {
        do {
            let (status, daten) = try await anschluss.schicke(
                Anfragen.heim(anmeldung: anschluss.anmeldung))
            zeile = try Assistentenzeile.ausHeim(status: status, daten: daten)
        } catch let fehler as Serverfehler {
            zeile = Assistentenzeile(stand: nil, modell: nil, satz: fehler.satz)
        } catch {
            zeile = Assistentenzeile(stand: nil, modell: nil,
                                     satz: "Der Heim-PC antwortet nicht — der Assistent wartet.")
        }
    }

    func sende() async {
        // ZU LANG ODER LEER: nichts geht hinaus, der Text bleibt im Feld, der Satz steht im
        // Hinweis (der Kern entscheidet, `Assistentengespraech.sende`).
        guard let bitte = gespraech.sende(eingabe, werkzeuge: zentrale.werkzeugeFuerAssistent()) else { return }
        eingabe = ""
        // DIE NACHRICHT ZURUECK INS FELD — sie kam nicht in den Verlauf. Nur, wenn das
        // Feld noch leer ist: Was inzwischen getippt wurde, wird nicht ueberschrieben.
        if let zurueck = await schicke(bitte), eingabe.isEmpty {
            eingabe = zurueck
        }
    }

    /// Eine Frage aus dem Gespraechsfeld der Knotenansicht (S3) — **dieselben Regeln** wie aus der
    /// Leiste (`Assistentengespraech.sende`): zu lang oder leer geht nichts hinaus, der Text bleibt
    /// in der Seite, der Satz steht im Hinweis. Ging sie hinaus, wird das Feld der Seite leer; kam sie
    /// nicht an, liegt sie wieder darin.
    func frageVonSeite(_ text: String) async {
        guard let bitte = gespraech.sende(text, werkzeuge: zentrale.werkzeugeFuerAssistent()) else { return }
        legeInsSeitenfeld("")
        if let zurueck = await schicke(bitte) {
            legeInsSeitenfeld(zurueck)
        }
    }

    /// «Ändern» aus der Knotenansicht: der Text der Karte ins Feld der Seite.
    func aendernVonSeite() {
        if let text = gespraech.aendere() { legeInsSeitenfeld(text) }
    }

    private func legeInsSeitenfeld(_ text: String) {
        seitenfeld = Assistentenlage.Feld(nummer: (seitenfeld?.nummer ?? 0) + 1, text: text)
    }

    /// Schickt die Bitte; gibt die Nachricht zurueck, wenn sie scheiterte (sie kam nicht in den Verlauf).
    ///
    /// Stufe 5: Nennt der Heim-PC Werkzeugschritte, fuehrt die App sie in der Knotenansicht aus und
    /// fragt mit den Ergebnissen weiter, bis er fertig ist. Wie viele, entscheidet der Heim-PC; was
    /// als naechstes hinausgeht, der Kern (`Assistentengespraech`) — hier wird nur ausgefuehrt.
    private func schicke(_ bitte: Assistentenbitte) async -> String? {
        var naechste: Assistentenbitte? = bitte
        do {
            while let b = naechste {
                naechste = nil
                let anfrage = try Anfragen.assistent(b, anmeldung: anschluss.anmeldung)
                let (status, daten) = try await anschluss.schicke(anfrage)
                gespraech.empfange(try Assistentenantwort.lies(status: status, daten: daten))
                fuehreNach(zentrale.stand)   // eine Karte kann schon entschieden sein
                while let schritt = gespraech.naechsterSchritt() {
                    let ergebnis = await zentrale.rufeFuerAssistent(schritt.aufruf, kennung: schritt.kennung)
                    if let weiter = gespraech.schrittErledigt(ergebnis) { naechste = weiter }
                }
            }
            return nil
        } catch {
            return gespraech.scheitert(Self.satz(zu: error))
        }
    }

    func anwenden() async {
        guard let vorschlag = gespraech.beginneAnwenden() else { return }
        do {
            let anfrage = try Anfragen.assistentAnwenden(vorschlag, ordner: ordner,
                                                         anmeldung: anschluss.anmeldung)
            let (status, daten) = try await anschluss.schicke(anfrage)
            gespraech.angewendet(try Rechenstart.lies(status: status, daten: daten))
        } catch {
            gespraech.scheitert(Self.satz(zu: error))
        }
        // NACH DEM ANWENDEN IST DAS SPRACHMODELL ENTLADEN — die Zeile soll das gleich
        // sagen und nicht erst beim naechsten Takt.
        await pruefeStand()
    }

    func ablehnen() { gespraech.lehneAb() }

    func aendern() {
        if let text = gespraech.aendere() { eingabe = text }
    }

    private static func satz(zu fehler: Error) -> String {
        if let f = fehler as? Serverfehler { return f.satz }
        if let f = fehler as? Rumpffehler { return f.satz }
        return "Der Heim-PC antwortete nicht (\(fehler.localizedDescription))."
    }
}

// =========================================================================== die Leiste

/// Die Seitenleiste nach Blatt 14. `beiStandpunkt` meldet den vorgeschlagenen Standpunkt,
/// damit der Plan ihn violett neben den heutigen grünen zeichnen kann (`nil`: keiner).
struct Assistentenleiste: View {
    /// Von aussen gehalten (`Arbeitsansicht`), damit das Gespraech dasselbe bleibt, wenn zwischen
    /// Knoten (Gespraechsfeld in der Seite) und Visbox-Seite (diese Leiste) gewechselt wird.
    @ObservedObject var modell: Assistentenmodell
    private let beiStandpunkt: (VorgeschlagenerStandpunkt?) -> Void
    /// Ohne Rechner: der Satz, warum der Assistent gesperrt ist (`Rechnersperre.satz`);
    /// `nil`, wenn er geht.
    private let gesperrt: String?
    /// Ob die KI-Leiste oben steht. **Nicht in der Knotenansicht** (Plan UI-Gleichheit S2,
    /// 20.10.2026): Dort traegt die Seite Claude-Marke, Karten und Selbstaendigkeit selbst.
    private let mitKi: Bool

    init(modell: Assistentenmodell, gesperrt: String? = nil,
         mitKi: Bool = true,
         beiStandpunkt: @escaping (VorgeschlagenerStandpunkt?) -> Void = { _ in }) {
        self.modell = modell
        self.gesperrt = gesperrt
        self.mitKi = mitKi
        self.beiStandpunkt = beiStandpunkt
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            // BLATT 30, FELD 1 (KI-Bedienung Stufe 3): Claude, der Assistent mit seinem Modell,
            // der Schalter «Selbständigkeit», der Strom und die Karten — vor dem Gespraech.
            if mitKi {
                Kileiste(assistentSatz: Assistentenkopf.satz(modell.zeile, heimEingerichtet: true),
                         zentrale: .gemeinsam, anschluss: .gemeinsam)
                Divider()
            }
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    // `angezeigt`, nicht `beitraege`: Die Nachricht, die gerade unterwegs ist,
                    // steht noch nicht im Verlauf, soll aber zu sehen sein.
                    ForEach(Array(modell.gespraech.angezeigt.enumerated()), id: \.offset) {
                        _, beitrag in
                        Beitragsblase(beitrag: beitrag)
                    }
                    if modell.gespraech.wartet {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small)
                            Text("Der Assistent antwortet …").foregroundStyle(.secondary)
                        }
                    }
                    if let karte = modell.gespraech.karte {
                        Vorschlagskarte(karte: karte,
                                        gesperrt: modell.gespraech.wartet || gesperrt != nil,
                                        anwenden: { Task { await modell.anwenden() } },
                                        ablehnen: { modell.ablehnen() },
                                        aendern: { modell.aendern() })
                    }
                    if let hinweis = modell.gespraech.hinweis {
                        Text(hinweis).font(.callout).foregroundStyle(.secondary)
                    }
                    Grenzen()
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            Eingabe(modell: modell, gesperrt: gesperrt)
        }
        .padding(16)
        .frame(minWidth: 300, idealWidth: 340, maxWidth: 420, maxHeight: .infinity,
               alignment: .top)
        .onChange(of: modell.gespraech.karte?.standpunkt) { _, neu in beiStandpunkt(neu) }
    }
}

// ======================================================================== die Teile

/// Violett: die Farbe des Vorschlags auf Blatt 14 — auf der Karte und im Plan.
enum Assistentenfarbe {
    static let violett = Color(red: 0.49, green: 0.36, blue: 0.86)
}

private struct Beitragsblase: View {
    let beitrag: Gespraechsbeitrag

    var body: some View {
        let mensch = beitrag.von == .mensch
        VStack(alignment: .leading, spacing: 0) {
            Text(beitrag.text)
                .textSelection(.enabled)
                .padding(10)
                .background(RoundedRectangle(cornerRadius: 10)
                    .fill(mensch ? Color.secondary.opacity(0.12) : Color.clear))
                .frame(maxWidth: .infinity, alignment: mensch ? .trailing : .leading)
            // OB SICH ETWAS GEAENDERT HAT (A1635), leise unter der Antwort wie in der Knotenansicht.
            if let zeile = beitrag.zeile {
                Text(zeile)
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, 10)
            }
        }
    }
}

private struct Vorschlagskarte: View {
    let karte: Assistentenkarte
    let gesperrt: Bool
    let anwenden: () -> Void
    let ablehnen: () -> Void
    let aendern: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Vorschlag:").font(.headline)
            ForEach(Array(karte.zeilen.enumerated()), id: \.offset) { _, zeile in
                Text("· " + zeile).fixedSize(horizontal: false, vertical: true)
            }
            if let zeit = karte.rechenzeit {
                Text(zeit).font(.callout).foregroundStyle(.secondary)
            }
            HStack(spacing: 8) {
                Button("Anwenden", action: anwenden)
                    .buttonStyle(Leistenknopf(betont: true))
                Button("Ablehnen", action: ablehnen)
                    .buttonStyle(Leistenknopf(betont: false))
                Button("Ändern", action: aendern)
                    .buttonStyle(Leistenknopf(betont: false))
            }
            .disabled(gesperrt)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .overlay(RoundedRectangle(cornerRadius: 10)
            .stroke(Assistentenfarbe.violett, lineWidth: 2))
    }
}

/// Ein Knopf mit **mindestens 44 pt** in beide Richtungen — selbst gezeichnet, weil die
/// Knopfformen von macOS ihre Höhe aus der Steuergrösse nehmen und 44 pt nicht erreichen.
private struct Leistenknopf: ButtonStyle {
    let betont: Bool
    @Environment(\.isEnabled) private var aktiv

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.medium))
            .padding(.horizontal, 14)
            .frame(minWidth: 44, minHeight: 44)
            .foregroundStyle(betont ? Color.white : Color.primary)
            .background(RoundedRectangle(cornerRadius: 8)
                .fill(betont ? Assistentenfarbe.violett : Color.secondary.opacity(0.15)))
            .opacity(!aktiv ? 0.45 : (configuration.isPressed ? 0.75 : 1))
            .contentShape(Rectangle())
    }
}

private struct Grenzen: View {
    var body: some View {
        (Text(Assistentengrenzen.titel + ": ").bold() + Text(Assistentengrenzen.satz))
            .font(.callout)
            .foregroundStyle(.secondary)
            .padding(10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .overlay(RoundedRectangle(cornerRadius: 8)
                .stroke(style: StrokeStyle(lineWidth: 1, dash: [5, 4]))
                .foregroundStyle(.secondary))
    }
}

private struct Eingabe: View {
    @ObservedObject var modell: Assistentenmodell
    let gesperrt: String?

    var body: some View {
        // OHNE RECHNER GESPERRT, MIT SATZ (Entscheid 103b): kein Feld, das nur einen Fehler
        // zurueckbraechte.
        if let satz = gesperrt {
            Text(satz)
                .font(.callout)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .fixedSize(horizontal: false, vertical: true)
        } else {
            feld
        }
    }

    @ViewBuilder
    private var feld: some View {
        // NUR BEI «BEREIT» EIN FELD. Sonst ein ruhiger Satz: warum nicht, und dass Bilder
        // trotzdem gehen. Ein Feld, das nichts abschickt, waere ein Bedienelement ohne
        // Wirkung.
        if let zeile = modell.zeile, zeile.nimmtEingabe {
            HStack(alignment: .bottom, spacing: 8) {
                TextField("Schreiben, was das Bild zeigen soll …", text: $modell.eingabe,
                          axis: .vertical)
                    .lineLimit(1...4)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit { Task { await modell.sende() } }
                Button("Senden") { Task { await modell.sende() } }
                    .buttonStyle(Leistenknopf(betont: true))
                    .disabled(modell.gespraech.wartet
                              || modell.eingabe.trimmingCharacters(in: .whitespacesAndNewlines)
                                  .isEmpty)
            }
        } else {
            Text(modell.zeile?.satz ?? "Der Assistent wird am Heim-PC nachgesehen …")
                .font(.callout)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
        }
    }
}
