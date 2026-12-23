import AppKit
import VisboxKern
import WebKit

/// Fragt, bevor die Visbox-Seite mit nicht abgelegten Strichen verschwindet (A1536).
///
/// Drei Wege fuehren hierher: das Fenster schliesst (`Fensterwache`), die App endet
/// (`Schlusswache`, auch beim Neustart nach dem Aktualisieren) und die Arbeit wechselt weg von der
/// Seite (`Arbeitsansicht`). Zeigt die App gerade die Knoten, kann sie die Seite nicht fragen, der
/// Speicher mit den Strichen ist aber noch da: Dann gilt die letzte Auskunft der Seite (A1585).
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
    /// Was die Seite beim letzten Wechsel zu den Knoten gesagt hat, und in welcher Ansicht. Geht diese
    /// Ansicht, geht auch ihr Speicher.
    private var letzte = Schliessfrage.Auskunft.nichts
    private weak var letzteIn: WKWebView?
    private var gemerkt: Schliessfrage.Auskunft { letzteIn == nil ? .nichts : letzte }

    /// Ob ohne Nachsehen feststeht, dass nichts zu verlieren ist.
    var frei: Bool { verworfen || (seite == nil && gemerkt == .nichts) }

    /// Die Ansicht ist weg und mit ihr, was in ihr aufbewahrt war.
    func vergiss(_ ansicht: WKWebView) {
        if letzteIn === ansicht { letzteIn = nil }
    }

    /// Ruft `fertig` mit `true`, wenn es weitergehen darf. Laeuft schon eine Frage, darf es nicht.
    func frage(endet: Bool = false, _ fertig: @escaping (Bool) -> Void) {
        guard !frei else { fertig(true); return }
        guard !fragt else { fertig(false); return }
        let beiDenKnoten = seite == nil
        siehNach(Schliessfrage.skript) { [self] auskunft in
            let text = beiDenKnoten ? Schliessfrage.textBeiDenKnoten(auskunft) : Schliessfrage.text(auskunft)
            let darf = text.map { Self.bestaetigt($0, zurueck: beiDenKnoten ? Schliessfrage.abbrechen : Schliessfrage.zurueck,
                                                  weiter: Schliessfrage.verwerfen) } ?? true
            fragt = false
            if darf && endet { verworfen = true }
            fertig(darf)
        }
    }

    /// Zu den Knoten in derselben Ansicht (A1585): Die Seite legt die Tafel in ihren Speicher, und die
    /// App merkt sich, was dort liegt. Gefragt wird nur, wenn das nicht gelingt.
    private func wechsle(_ weiter: @escaping () -> Void) {
        guard let seite else { weiter(); return }
        guard !fragt else { return }
        siehNach(Schliessfrage.wechselskript) { [self] auskunft in
            let text = Schliessfrage.wechseltext(auskunft)
            let darf = text.map { Self.bestaetigt($0, zurueck: Schliessfrage.zurueck, weiter: Schliessfrage.trotzdem) } ?? true
            fragt = false
            guard darf else { return }
            // WER TROTZDEM GEHT, laesst vielleicht einen frueheren Stand der Tafel im Speicher zurueck.
            letzte = text == nil ? auskunft : .unklar
            letzteIn = seite
            weiter()
        }
    }

    /// Fragt die Seite, hoechstens `Schliessfrage.frist` lang; ohne Seite gilt die letzte Auskunft.
    private func siehNach(_ skript: String, _ fertig: @escaping (Schliessfrage.Auskunft) -> Void) {
        fragt = true
        let vorher = gemerkt
        guard let seite else {
            // ERST NACH DEM RUECKWEG, wie die Antwort der Seite: Das Fenster und die App warten dann schon.
            RunLoop.main.perform(inModes: [.common]) { MainActor.assumeIsolated { fertig(vorher) } }
            return
        }
        var beantwortet = false
        let entscheide: (Schliessfrage.Auskunft) -> Void = { auskunft in
            guard !beantwortet else { return }      // die Frist und die Antwort, nur die erste zaehlt
            beantwortet = true
            fertig(auskunft)
        }
        let frist = Timer(fire: Date(timeIntervalSinceNow: Schliessfrage.frist), interval: 0, repeats: false) { _ in
            MainActor.assumeIsolated { entscheide(.unklar) }
        }
        RunLoop.main.add(frist, forMode: .common)
        seite.callAsyncJavaScript(skript, arguments: [:], in: nil, in: .page) { ergebnis in
            MainActor.assumeIsolated {
                frist.invalidate()
                entscheide(Schliessfrage.auskunft(try? ergebnis.get(), gemerkt: vorher))
            }
        }
    }

    /// Fuer Knoepfe: erst die Frage, dann weiter. Ein Knopf wird immer auf dem Hauptfaden gedrueckt.
    nonisolated static func nachFrage(_ weiter: @escaping () -> Void) {
        MainActor.assumeIsolated { gemeinsam.frage { darf in if darf { weiter() } } }
    }

    /// Der Weg zu den Knoten: Die Ansicht und ihr Speicher bleiben.
    struct ZuDenKnoten {
        let weiter: () -> Void
    }

    nonisolated static func nachFrage(_ wechsel: ZuDenKnoten) {
        MainActor.assumeIsolated { gemeinsam.wechsle(wechsel.weiter) }
    }

    /// EIN EIGENES FENSTER, KEIN BLATT AM HAUPTFENSTER: Dort haengt vielleicht schon eines (etwa
    /// «Aktualisieren»), und dann erschiene die Frage nie.
    private static func bestaetigt(_ text: (titel: String, satz: String), zurueck: String, weiter: String) -> Bool {
        let hinweis = NSAlert()
        hinweis.alertStyle = .warning
        hinweis.messageText = text.titel
        hinweis.informativeText = text.satz
        // ESCAPE HEISST ZURUECK, und der andere Knopf hat keine Taste: Niemand verwirft aus Versehen.
        hinweis.addButton(withTitle: zurueck).keyEquivalent = "\u{1b}"
        let weg = hinweis.addButton(withTitle: weiter)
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
