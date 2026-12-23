import AppKit
import CoreImage
import SwiftUI
import VisboxKern

/// Das Blatt «Koppeln» nach **Blatt 17** (Owner-Entscheid 83, 13.10.2026) — statt drei Felder
/// abzutippen, sucht der Mac den Heim-PC selbst und koppelt sich mit einer Zahl.
///
/// 1. **Suchen:** die gefundenen Visbox-Heim-PCs; nur antwortende sind wählbar.
/// 2. **Zahl:** «Weiter» fordert sie an — sie erscheint am Heim-PC (Fenster und Mitteilung).
///    Feld für 6 Ziffern, «Koppeln», «Neue Zahl anfordern»; nach 3 Fehlversuchen die Meldung.
/// 3. **Verbunden:** mit den Startzeilen.
///
/// Klein darunter **«Von Hand eintragen …»** (83c) — der bisherige Dialog `Einrichten` —
/// und seit «Visbox eigenständig», Schritt 6 (20.10.2026) **«Wer rechnet? …»**: die
/// Rechner-Wahl je Arbeit (`Rechnerwahlansicht`, Blatt 28, Feld 2) — und seit der KI-Bedienung
/// Stufe 3 (20.10.2026) **«Claude über MCP …»** (`Claudeeinrichten`, Blatt 30, Feld 3).
///
/// Was ein Schritt heisst, steht im Kern (`Koppelablauf`); hier wird nur gezeigt und
/// gedrückt.
///
/// *Gebaut, am Gerät unbestätigt (13.10.2026).*
struct Koppeln: View {
    @ObservedObject var leitung: Heimleitung
    /// Der Takt der Leitung — für den Zusatz «· verbunden» in «Wer rechnet?».
    @ObservedObject var leitungstakt: Leitungssteuerung
    let fertig: () -> Void
    /// Womit das Blatt aufgeht, wenn die Knotenansicht danach fragt: «rechner» («Wer rechnet?»,
    /// der Heim-PC-Chip), «claude» («Claude über MCP»), sonst die Kopplung (Plan UI-Gleichheit S1).
    var anfang: String?

    @StateObject private var sucher = Heimsucher()
    @State private var ablauf = Koppelablauf()
    @State private var auswahl: String?
    @State private var zahl = ""
    @State private var vonHand = false
    @State private var rechner = false
    /// Einrichten › Claude über MCP (Blatt 30, Feld 3; KI-Bedienung Stufe 3).
    @State private var claude = false
    @State private var arbeitet = false
    /// Der eingefügte Link vom Heim-PC (A1529), bis er gebraucht oder verworfen ist.
    @State private var link: Koppellink?
    @State private var linksatz: String?

    var body: some View {
        Group {
            if claude {
                Claudeeinrichten(anschluss: .gemeinsam, zurueck: { claude = false })
            } else if rechner {
                Rechnerwahlansicht(leitung: leitung, leitungstakt: leitungstakt,
                                   zurueck: { rechner = false })
            } else if Testbau.aktiv {
                // A0255, E144: Der Testbau koppelt nicht (keine Zahl am Heim-PC anfordern, nichts eintragen).
                VStack(alignment: .leading, spacing: 16) {
                    Text("Koppeln")
                        .font(Macschriften.schrift(.titel, 30))
                    Text(Testbau.satzKoppeln)
                        .font(Macschriften.schrift(.text, 14))
                        .foregroundStyle(Startfarbe.leise)
                        .fixedSize(horizontal: false, vertical: true)
                    Button("Schliessen") { fertig() }
                        .keyboardShortcut(.defaultAction)
                }
                .padding(28)
                .frame(width: 560)
            } else if vonHand {
                VStack(alignment: .leading, spacing: 0) {
                    Einrichten(leitung: leitung, fertig: fertig)
                    Button("← Zurück zur Suche") { vonHand = false }
                        .buttonStyle(.link)
                        .padding([.horizontal, .bottom], 28)
                }
            } else {
                VStack(alignment: .leading, spacing: 16) {
                    switch ablauf.schritt {
                    case .suchen: suchen
                    case .zahl: zahlSchritt
                    case .verbunden: verbunden
                    }
                }
                .padding(28)
                .frame(width: 560)
            }
        }
        .onAppear {
            // A0255: Der Testbau sucht keinen Heim-PC zum Koppeln.
            if !Testbau.aktiv { sucher.starte() }
            // AUS DER KNOTENANSICHT GEFRAGT: gleich beim gewünschten Teil.
            if anfang == "rechner" { rechner = true }
            if anfang == "claude" { claude = true }
        }
        .onDisappear { sucher.halte() }
    }

    // ================================================================ 1 · suchen

    private var suchen: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Mit dem Heim-PC koppeln")
                .font(Macschriften.schrift(.titel, 30))
            Text("Der Mac sucht den Heim-PC selbst — im eigenen Tailscale-Netz und im WLAN zu "
                 + "Hause. Danach eine Zahl, die am Heim-PC erscheint, und fertig.")
                .font(Macschriften.schrift(.text, 14))
                .foregroundStyle(Startfarbe.leise)
                .fixedSize(horizontal: false, vertical: true)

            VStack(spacing: 8) {
                ForEach(sucher.suche.kandidaten) { k in
                    kandidatenzeile(k)
                }
                if sucher.suche.kandidaten.isEmpty {
                    Text(sucher.sucht ? "Es wird gesucht …" : "Noch kein Heim-PC gefunden.")
                        .font(Macschriften.schrift(.text, 13))
                        .foregroundStyle(Startfarbe.leise)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(14)
                        .background(RoundedRectangle(cornerRadius: 10).fill(Startfarbe.karte))
                }
            }

            ForEach([sucher.tailscaleSatz, sucher.wlanSatz].compactMap { $0 }, id: \.self) { s in
                Text(s)
                    .font(Macschriften.schrift(.text, 12))
                    .foregroundStyle(Startfarbe.leise)
                    .fixedSize(horizontal: false, vertical: true)
            }

            linkteil

            // A0269 (Geräteprobe 0.3.75 Teil 2): Verweise und Knöpfe in zwei Zeilen — in einer
            // Zeile kürzte das Blatt die Knöpfe auf «Neu suc…» und «Abbrech…».
            HStack {
                Button("Von Hand eintragen …") { vonHand = true }
                    .buttonStyle(.link)
                    .font(Macschriften.schrift(.text, 12))
                Button(Rechnerwahl.titel + " …") { rechner = true }
                    .buttonStyle(.link)
                    .font(Macschriften.schrift(.text, 12))
                Button(Claudeeinrichtung.titel + " …") { claude = true }
                    .buttonStyle(.link)
                    .font(Macschriften.schrift(.text, 12))
                Spacer()
            }
            HStack {
                Spacer()
                Button("Neu suchen") { sucher.starte() }
                if !leitung.braucheEinrichten {
                    Button("Abbrechen", action: fertig)
                        .keyboardShortcut(.cancelAction)
                }
                Button("Weiter") { Task { await weiter() } }
                    .keyboardShortcut(.defaultAction)
                    .disabled(gewaehlt == nil || arbeitet)
            }
        }
    }

    /// Der Weg ohne Zahl (A1529): Link oder Bild vom Heim-PC einfügen. Er geht auch, wenn ein anderes
    /// Gerät die Zahlen verbraucht. Der Schlüssel selbst steht nirgends im Fenster.
    @ViewBuilder
    private var linkteil: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let link {
                Text(link.kennung)
                    .font(Macschriften.schrift(.text, 14, .semibold))
                    .fixedSize(horizontal: false, vertical: true)
                Text("Steht am Heim-PC genau das Gleiche? Nur dann koppeln.")
                    .font(Macschriften.schrift(.text, 12))
                    .foregroundStyle(Startfarbe.leise)
                HStack {
                    Button("Mit Link koppeln") { Task { await koppeln(mit: link) } }
                        .disabled(arbeitet)
                    Button("Verwerfen") { self.link = nil }
                        .disabled(arbeitet)
                }
            } else {
                Text("Oder ohne Zahl: am Heim-PC «Gerät koppeln» öffnen, den Link kopieren oder das "
                     + "Bild aufnehmen, und hier einfügen.")
                    .font(Macschriften.schrift(.text, 12))
                    .foregroundStyle(Startfarbe.leise)
                    .fixedSize(horizontal: false, vertical: true)
                Button("Link oder Bild einfügen") { fuegeEin() }
                    .disabled(arbeitet)
            }
            if let linksatz {
                Text(linksatz)
                    .font(Macschriften.schrift(.text, 13))
                    .foregroundStyle(Startfarbe.rot)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func fuegeEin() {
        let ablage = NSPasteboard.general
        // DAS BILD ZUERST: Eine im Finder kopierte Bilddatei bringt auch ihren Namen als Text mit.
        let texte = NSImage(pasteboard: ablage).map(Koppeln.qrTexte)
            ?? [ablage.string(forType: .string) ?? ""]
        linksatz = Koppellink.satzKeinLink
        for text in texte {
            switch Koppellink.lies(text) {
            case .gut(let gelesen):
                link = gelesen
                linksatz = nil
                return
            case .schlecht(let satz):
                linksatz = satz
            }
        }
    }

    /// Was die QR-Codes auf einem Bild sagen, mit CoreImage gelesen (Plattform).
    private static func qrTexte(_ bild: NSImage) -> [String] {
        guard let daten = bild.tiffRepresentation, let ci = CIImage(data: daten) else { return [] }
        let leser = CIDetector(ofType: CIDetectorTypeQRCode, context: nil,
                               options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])
        return (leser?.features(in: ci) ?? []).compactMap { ($0 as? CIQRCodeFeature)?.messageString }
    }

    @MainActor
    private func koppeln(mit link: Koppellink) async {
        arbeitet = true
        var ergebnis = await sucher.verbinde(link)
        arbeitet = false
        if case .verbunden(let zugang, _) = ergebnis, let fehler = leitung.richteEin(zugang: zugang) {
            ergebnis = .fehler(satz: fehler)
        }
        ablauf.mitLink(ergebnis)
        linksatz = ablauf.satz
        // KAM NICHTS AN, gilt der Link noch: Er bleibt für den zweiten Versuch stehen.
        if case .fehler = ergebnis { return }
        self.link = nil
    }

    private var gewaehlt: Heimkandidat? {
        sucher.suche.waehlbare.first { $0.id == auswahl } ?? (sucher.suche.waehlbare.count == 1
            ? sucher.suche.waehlbare.first : nil)
    }

    /// Eine Zeile der Liste. Wählbar: ein Knopf. Gesperrt: **kein Knopf**, sondern eine Beschriftung.
    ///
    /// A0282, derselbe Weg wie die Rechnerwahl (A0270 Runde 2, `Rechnerfeld` in
    /// `Rechnerwahlansicht.swift`): Eine halb durchsichtig gezeichnete Zeile (`.opacity(0.6)`) lässt
    /// Schrift und Rand gemeinsam auf den Grund verblassen, und `.disabled(_:)` hat bei Apple keinen
    /// genannten Dimmfaktor. Gesperrt heisst darum: eigene, deckende Farben aus `Startfarbe` (leise
    /// Schrift, leiser gestrichelter Rand auf der Fläche, jede mindestens 3:1 gegen ihren Grund, hell
    /// und dunkel; gerechnet in `tests/test_koppeln_gesperrt_kontrast_a0282.py`), und für Hilfsmittel
    /// `isStaticText` ohne `isButton`, mit `accessibilityRespondsToUserInteraction(false)`. VoiceOver
    /// liest Name und Satz in einem. Am echten Mac gehört das Hören zur Geräteprobe (A0270 Satz 3).
    @ViewBuilder
    private func kandidatenzeile(_ k: Heimkandidat) -> some View {
        if k.waehlbar {
            Button {
                auswahl = k.id
            } label: { zeileninhalt(k) }
            .buttonStyle(.plain)
        } else {
            zeileninhalt(k)
                .accessibilityElement(children: .combine)
                .accessibilityRemoveTraits(.isButton)
                .accessibilityAddTraits(.isStaticText)
                .accessibilityRespondsToUserInteraction(false)
        }
    }

    private func zeileninhalt(_ k: Heimkandidat) -> some View {
        let an = k.waehlbar && gewaehlt?.id == k.id
        return HStack(spacing: 12) {
            Circle()
                .fill(k.waehlbar ? Startfarbe.gruen : Startfarbe.leise)
                .frame(width: 10, height: 10)
            VStack(alignment: .leading, spacing: 2) {
                Text(k.anzeigename)
                    .font(Macschriften.schrift(.text, 15, .semibold))
                    .foregroundStyle(k.waehlbar ? Color.primary : Startfarbe.leise)
                Text(k.satz)
                    .font(Macschriften.schrift(.text, 12))
                    .foregroundStyle(Startfarbe.leise)
            }
            Spacer()
            if an { Image(systemName: "checkmark") }
        }
        .padding(12)
        .contentShape(Rectangle())
        .background(RoundedRectangle(cornerRadius: 10)
            .fill(an ? Startfarbe.gruenKnopf : (k.waehlbar ? Startfarbe.karte : Startfarbe.flaeche)))
        .overlay(RoundedRectangle(cornerRadius: 10)
            .stroke(an ? Startfarbe.gruen : (k.waehlbar ? Startfarbe.linie : Startfarbe.leise),
                    style: StrokeStyle(lineWidth: 1, dash: k.waehlbar ? [] : [4, 3])))
    }

    @MainActor
    private func weiter() async {
        guard let k = gewaehlt, ablauf.waehle(k) else { return }
        zahl = ""
        await fordereAn()
    }

    // ================================================================ 2 · die Zahl

    private var zahlSchritt: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Die Zahl vom Heim-PC")
                .font(Macschriften.schrift(.titel, 30))
            Text("Am Heim-PC erscheint jetzt eine sechsstellige Zahl — im Fenster des Dienstes "
                 + "und als Mitteilung. Sie gilt 5 Minuten und einmal.")
                .font(Macschriften.schrift(.text, 14))
                .foregroundStyle(Startfarbe.leise)
                .fixedSize(horizontal: false, vertical: true)
            if let k = ablauf.gewaehlt {
                Text(k.anzeigename + " · " + k.satz)
                    .font(Macschriften.schrift(.zahl, 12))
                    .foregroundStyle(Startfarbe.leise)
                if case .antwortet(_, let abdruck?) = k.stand {
                    Text("Zeichen des Heim-PC: \(Fingerabdruck.zeichen(abdruck)) — steht auch im "
                         + "Fenster am Heim-PC. Wer ganz sicher sein will, vergleicht.")
                        .font(Macschriften.schrift(.text, 12))
                        .foregroundStyle(Startfarbe.leise)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            TextField("", text: $zahl, prompt: Text(verbatim: "000000"))
                .textFieldStyle(.roundedBorder)
                .font(Macschriften.schrift(.zahl, 28))
                .multilineTextAlignment(.center)
                .frame(maxWidth: 260)
                .onSubmit { Task { await koppeln() } }
                .disabled(ablauf.geschlossen)
            if let satz = ablauf.satz {
                Text(satz)
                    .font(Macschriften.schrift(.text, 13))
                    .foregroundStyle(ablauf.geschlossen ? Startfarbe.rot : Startfarbe.leise)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                Button("Zurück") { ablauf.zurueck() }
                Spacer()
                Button("Neue Zahl anfordern") { Task { await fordereAn() } }
                    .disabled(arbeitet)
                Button("Koppeln") { Task { await koppeln() } }
                    .keyboardShortcut(.defaultAction)
                    .disabled(arbeitet || !ablauf.darfKoppeln(zahl))
            }
        }
    }

    @MainActor
    private func fordereAn() async {
        guard let k = ablauf.gewaehlt else { return }
        arbeitet = true
        ablauf.angefordert(await sucher.fordereAn(bei: k))
        arbeitet = false
    }

    @MainActor
    private func koppeln() async {
        guard let k = ablauf.gewaehlt, ablauf.darfKoppeln(zahl),
              let z = Kopplungszahl(zahl) else { return }
        arbeitet = true
        let ergebnis = await sucher.verbinde(k, zahl: z)
        arbeitet = false
        if case .verbunden(let zugang, _) = ergebnis {
            if let fehler = leitung.richteEin(zugang: zugang) {
                ablauf.verbinden(.fehler(satz: fehler))
                return
            }
        }
        ablauf.verbinden(ergebnis)
        zahl = ""
    }

    // ================================================================ 3 · verbunden

    private var verbunden: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Verbunden")
                .font(Macschriften.schrift(.titel, 30))
            Text("Adresse und Benutzer sind gemerkt, das Kennwort liegt im Schlüsselbund dieses "
                 + "Mac. Die Zeilen bauen sich jetzt auf.")
                .font(Macschriften.schrift(.text, 14))
                .foregroundStyle(Startfarbe.leise)
                .fixedSize(horizontal: false, vertical: true)
            TimelineView(.periodic(from: .now, by: 1)) { zeit in
                VStack(spacing: 8) {
                    ForEach(Startzeile.allCases, id: \.self) { zeile in
                        Zeilenkarte(zeile: zeile, stand: leitung.bild[zeile], jetzt: zeit.date)
                    }
                }
            }
            HStack {
                Button(Rechnerwahl.titel + " …") { rechner = true }
                    .buttonStyle(.link)
                    .font(Macschriften.schrift(.text, 12))
                Button(Claudeeinrichtung.titel + " …") { claude = true }
                    .buttonStyle(.link)
                    .font(Macschriften.schrift(.text, 12))
                Spacer()
                Button("Fertig", action: fertig)
                    .keyboardShortcut(.defaultAction)
            }
        }
    }
}
