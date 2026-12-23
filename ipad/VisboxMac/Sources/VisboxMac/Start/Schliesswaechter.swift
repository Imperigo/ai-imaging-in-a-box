import AppKit
import VisboxKern
import WebKit

/// Fragt, bevor die Visbox-Seite mit nicht abgelegten Strichen verschwindet (A1536).
///
/// Drei Wege fuehren hierher: das Fenster schliesst (`Fensterwache`), die App endet
/// (`Schlusswache`, auch beim Neustart nach dem Aktualisieren) und die Arbeit wechselt weg von der
/// Seite (`Arbeitsansicht`). Zeigt die App gerade die Knoten, gibt es keine Tafel und keine Frage.
///
/// MIT ZEITGEBER UND RUECKRUF STATT `Task`: Waehrend die App auf ihr Ende wartet, laeuft die
/// Hauptschlange womoeglich nicht weiter, ein Zeitgeber in `.common` schon.
@MainActor
final class Schliesswaechter {
    static let gemeinsam = Schliesswaechter()

    /// Die Ansicht, solange sie die Visbox-Seite zeigt.
    weak var seite: WKWebView?
    /// Schon beantwortet: Fenster und App enden gerade. Kommt das Fenster wieder, gilt es nicht mehr.
    var verworfen = false
    private var fragt = false

    /// Ob ohne Nachsehen feststeht, dass nichts zu verlieren ist.
    var frei: Bool { seite == nil || verworfen }

    /// Ruft `fertig` mit `true`, wenn es weitergehen darf. Laeuft schon eine Frage, darf es nicht.
    func frage(endet: Bool = false, _ fertig: @escaping (Bool) -> Void) {
        guard let seite, !verworfen else { fertig(true); return }
        guard !fragt else { fertig(false); return }
        fragt = true
        var beantwortet = false
        let entscheide: (Schliessfrage.Auskunft) -> Void = { [self] auskunft in
            guard !beantwortet else { return }      // die Frist und die Antwort, nur die erste zaehlt
            beantwortet = true
            var darf = true
            if let text = Schliessfrage.text(auskunft) { darf = Self.verwirft(text) }
            fragt = false
            if darf && endet { verworfen = true }
            fertig(darf)
        }
        let frist = Timer(fire: Date(timeIntervalSinceNow: Schliessfrage.frist), interval: 0, repeats: false) { _ in
            MainActor.assumeIsolated { entscheide(.unklar) }
        }
        RunLoop.main.add(frist, forMode: .common)
        seite.callAsyncJavaScript(Schliessfrage.skript, arguments: [:], in: nil, in: .page) { ergebnis in
            MainActor.assumeIsolated {
                frist.invalidate()
                entscheide(Schliessfrage.auskunft(try? ergebnis.get()))
            }
        }
    }

    /// Fuer Knoepfe: erst die Frage, dann weiter. Ein Knopf wird immer auf dem Hauptfaden gedrueckt.
    nonisolated static func nachFrage(_ weiter: @escaping () -> Void) {
        MainActor.assumeIsolated { gemeinsam.frage { darf in if darf { weiter() } } }
    }

    /// EIN EIGENES FENSTER, KEIN BLATT AM HAUPTFENSTER: Dort haengt vielleicht schon eines (etwa
    /// «Aktualisieren»), und dann erschiene die Frage nie.
    private static func verwirft(_ text: (titel: String, satz: String)) -> Bool {
        let hinweis = NSAlert()
        hinweis.alertStyle = .warning
        hinweis.messageText = text.titel
        hinweis.informativeText = text.satz
        // ESCAPE HEISST ZURUECK, und «Verwerfen» hat keine Taste: Niemand verwirft aus Versehen.
        hinweis.addButton(withTitle: Schliessfrage.zurueck).keyEquivalent = "\u{1b}"
        let weg = hinweis.addButton(withTitle: Schliessfrage.verwerfen)
        weg.keyEquivalent = ""
        weg.hasDestructiveAction = true
        NSApp.activate()
        return hinweis.runModal() == .alertSecondButtonReturn
    }
}

/// Steht vor dem Fenster und reicht alles Uebrige an den bisherigen Empfaenger (SwiftUI) weiter.
@MainActor
final class Fensterwache: NSObject, NSWindowDelegate {
    private static let gemeinsam = Fensterwache()
    private nonisolated(unsafe) weak var bisher: (NSObject & NSWindowDelegate)?

    /// Mehrfach gerufen, haengt sie sich nur einmal ein; setzt SwiftUI sich neu, wieder davor.
    static func haengeAn(_ fenster: NSWindow?) {
        guard let fenster, fenster.delegate !== gemeinsam else { return }
        gemeinsam.bisher = fenster.delegate as? NSObject & NSWindowDelegate
        fenster.delegate = gemeinsam
    }

    func windowShouldClose(_ fenster: NSWindow) -> Bool {
        if bisher?.windowShouldClose?(fenster) == false { return false }
        let waechter = Schliesswaechter.gemeinsam
        if waechter.frei { return true }
        waechter.frage(endet: true) { darf in
            if darf { fenster.close() }
        }
        return false
    }

    func windowDidBecomeKey(_ nachricht: Notification) {
        Schliesswaechter.gemeinsam.verworfen = false
        bisher?.windowDidBecomeKey?(nachricht)
    }

    override nonisolated func responds(to art: Selector!) -> Bool {
        super.responds(to: art) || bisher?.responds(to: art) == true
    }

    override nonisolated func forwardingTarget(for art: Selector!) -> Any? {
        bisher
    }
}

/// Beenden mit ⌘Q, aus dem Dock, beim Abmelden und beim Neustart.
@MainActor
final class Schlusswache: NSObject, NSApplicationDelegate {
    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        let waechter = Schliesswaechter.gemeinsam
        if waechter.frei { return .terminateNow }
        waechter.frage(endet: true) { darf in
            // ERST NACH DIESER ANTWORT: `reply` gilt nur, wenn die App schon wartet.
            RunLoop.main.perform(inModes: [.common]) {
                MainActor.assumeIsolated { app.reply(toApplicationShouldTerminate: darf) }
            }
        }
        return .terminateLater
    }
}
