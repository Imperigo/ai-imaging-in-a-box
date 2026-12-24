import Foundation
import XCTest
import VisboxKern

/// Das Prüfzeichen am Bild — geprüft an dem, **was am Bild steht**: Farbe, Wort, Zahl und
/// Vorbehalt, für jede Kombination aus Urteil, Lesart, Zahl und Hinweisen.
final class PruefzeichenTests: XCTestCase {

    private let urteile: [Urteil] = [.bestanden, .durchgefallen, .nichtGemessen]
    private let zahlen: [Double?] = [nil, 0, 0.93, 0.36, -0.001, .nan, .infinity]
    private let hinweislisten: [[String]] = [
        [],
        ["SKIZZE NICHT ANGEKOMMEN: z-image-turbo nimmt gemessen kein Ausgangsbild an (x)."],
        ["Ein anderer Hinweis."],
    ]

    /// Jede Kombination, die ein Bild haben kann.
    private func alleZeichen() -> [(Urteil, Bildlesart, Double?, Pruefzeichen)] {
        var alle: [(Urteil, Bildlesart, Double?, Pruefzeichen)] = []
        for u in urteile {
            for l in Bildlesart.allCases {
                for z in zahlen {
                    for h in hinweislisten {
                        alle.append((u, l, z, Pruefzeichen(urteil: u, lesart: l, pruefzahl: z,
                                                           unterschied: z, hinweise: h)))
                    }
                }
            }
        }
        return alle
    }

    // ------------------------------------------------ nicht gemessen ist nie bestanden

    func testNichtGemessenSiehtNieAusWieBestanden() {
        let bestanden = Zeichenart.bestanden
        for (u, _, z, zeichen) in alleZeichen() where u == .nichtGemessen {
            XCTAssertNotEqual(zeichen.art, .bestanden, "nicht gemessen, Zahl \(String(describing: z))")
            XCTAssertNotEqual(zeichen.art.rand, bestanden.rand)
            XCTAssertNotEqual(zeichen.art.schrift, bestanden.schrift)
            XCTAssertFalse(zeichen.zeile.contains(bestanden.wort), zeichen.zeile)
            // UND NICHT WIE GAR NICHTS: ein Wort steht immer da.
            XCTAssertFalse(zeichen.zeile.isEmpty)
        }
    }

    func testNichtGemessenTraegtNieEineZahl() {
        // Auch wenn eine mitkommt: ohne Messung ist sie nicht die Zahl dieses Urteils.
        for (u, _, _, zeichen) in alleZeichen() where u == .nichtGemessen {
            XCTAssertEqual(zeichen.zahl, .keine, zeichen.zeile)
            XCTAssertFalse(zeichen.zeile.contains(where: { $0.isNumber }), zeichen.zeile)
        }
    }

    func testNichtGemessenBeimPruefenHatSeinEigenesZeichen() {
        let z = Pruefzeichen(urteil: .nichtGemessen, lesart: .pruefen, pruefzahl: 0.93)
        XCTAssertEqual(z.art, .nichtGemessen)
        XCTAssertEqual(z.zeile, "NICHT GEMESSEN")
        XCTAssertTrue(z.art.gestrichelt, "von weitem und ohne Farbensehen unterscheidbar")
        XCTAssertFalse(Zeichenart.bestanden.gestrichelt)
    }

    // ------------------------------------------------------ eine fehlende Zahl ist nie 0

    func testEineFehlendeZahlWirdNie000() {
        for (_, _, z, zeichen) in alleZeichen() where z == nil || !(z!.isFinite) {
            XCTAssertFalse(zeichen.zeile.contains("0.00"), zeichen.zeile)
            XCTAssertNotEqual(zeichen.zahl, .wert("0.00"))
        }
        let ohne = Pruefzeichen(urteil: .bestanden, lesart: .pruefen, pruefzahl: nil)
        XCTAssertEqual(ohne.zahl, .fehlt)
        XCTAssertEqual(ohne.zeile, "GROB GEPRÜFT · ohne Zahl",
                       "das Urteil verlangt eine Zahl, und dass sie fehlt, steht da")
        XCTAssertEqual(Pruefzeichen(urteil: .durchgefallen, lesart: .pruefen,
                                    pruefzahl: .nan).zeile, "DURCHGEFALLEN · ohne Zahl")
    }

    func testEineEchteNullBleibtNull() {
        // Die Gegenprobe: Eine gemessene 0 ist eine Zahl und wird geschrieben.
        XCTAssertEqual(Pruefzeichen(urteil: .durchgefallen, lesart: .pruefen,
                                    pruefzahl: 0).zeile, "DURCHGEFALLEN · 0.00")
        XCTAssertEqual(Pruefzeichen(urteil: .durchgefallen, lesart: .pruefen,
                                    pruefzahl: -0.001).zeile, "DURCHGEFALLEN · 0.00")
    }

    func testFarbeWortUndZahlWieImEntwurf() {
        XCTAssertEqual(Pruefzeichen(urteil: .bestanden, lesart: .pruefen,
                                    pruefzahl: 0.93).zeile, "GROB GEPRÜFT · 0.93")
        XCTAssertEqual(Pruefzeichen(urteil: .durchgefallen, lesart: .pruefen,
                                    pruefzahl: 0.364).zeile, "DURCHGEFALLEN · 0.36")
        XCTAssertEqual(Zeichenart.bestanden.rand.hex, "#4ea373")
        XCTAssertEqual(Zeichenart.bestanden.schrift.hex, "#8fd4ac")
        XCTAssertEqual(Zeichenart.durchgefallen.rand.hex, "#e2776f")
        XCTAssertEqual(Zeichenart.nichtGemessen.rand.hex, "#c8a53f")
        XCTAssertEqual(Zeichenart.entwurf.rand.hex, "#6fb3d2")
    }

    // ------------------------------------------------------------------- der Entwurf

    func testDerEntwurfSprichtKeinUrteil() {
        for (_, l, _, zeichen) in alleZeichen() where l == .entwerfen {
            XCTAssertEqual(zeichen.art, .entwurf)
            for wort in [Zeichenart.bestanden.wort, Zeichenart.durchgefallen.wort] {
                XCTAssertFalse(zeichen.zeile.contains(wort), zeichen.zeile)
            }
        }
        let z = Pruefzeichen(urteil: .bestanden, lesart: .entwerfen, pruefzahl: 0.93)
        XCTAssertEqual(z.zeile, "ENTWURF — NICHT GEPRÜFT",
                       "die Prüfzahl ist beim Entwerfen nicht die Zahl des Zeichens")
        XCTAssertEqual(Pruefzeichen(urteil: .bestanden, lesart: .entwerfen, pruefzahl: 0.93,
                                    unterschied: 0.31).zeile,
                       "ENTWURF — NICHT GEPRÜFT · Unterschied 0.31")
    }

    /// **Die Schwelle nur neben einer Prüfzahl** — und beim Entwerfen nie, auch wenn ein
    /// Unterschied dasteht (Durchsicht der Verdrahtung, 22.09.2026: dieser Teil war unbewacht,
    /// die Mutation `if true, case .wert = zahl` blieb grün). Beim Entwerfen ist die Zahl ein
    /// Unterschied und keine Prüfzahl; eine Schwelle daneben läse sich wie ein Urteil.
    func testDieSchwelleNurNebenEinerPruefzahl() {
        for u in urteile {
            let e = Pruefzeichen(urteil: u, lesart: .entwerfen, pruefzahl: 0.93,
                                 unterschied: 0.31, schwelle: 0.8)
            XCTAssertNil(e.schwelle, "Entwurf, \(u)")
            XCTAssertFalse(e.vorlesetext.contains("0.80"), e.vorlesetext)
            XCTAssertFalse(e.zeilen.joined().contains("0.80"), "\(e.zeilen)")
        }
        // Die Gegenprobe: dieselben Werte geprüft gelesen tragen sie.
        XCTAssertEqual(Pruefzeichen(urteil: .bestanden, lesart: .pruefen, pruefzahl: 0.93,
                                    unterschied: 0.31, schwelle: 0.8).schwelle, "0.80")
        XCTAssertEqual(Pruefzeichen(urteil: .durchgefallen, lesart: .pruefen, pruefzahl: 0.36,
                                    schwelle: 0.8).schwelle, "0.80")
        // Ohne Messung und neben «ohne Zahl» keine.
        XCTAssertNil(Pruefzeichen(urteil: .nichtGemessen, lesart: .pruefen, pruefzahl: 0.93,
                                  schwelle: 0.8).schwelle)
        XCTAssertNil(Pruefzeichen(urteil: .bestanden, lesart: .pruefen, pruefzahl: nil,
                                  schwelle: 0.8).schwelle)
    }

    // ------------------------------------------------------- das Zeichen des Servers

    func testEinUnbekanntesZeichenWirdNichtGeraten() {
        for roh in ["ungeprueft", "", "BESTANDEN", "true"] {
            let z = Pruefzeichen(zeichen: roh, lesart: .pruefen, pruefzahl: 0.93)
            XCTAssertEqual(z.art, .unbekannt, roh)
            XCTAssertEqual(z.zahl, .keine, roh)
            XCTAssertFalse(z.zeile.isEmpty, "kein Zeichen sähe aus wie kein Problem")
        }
        XCTAssertEqual(Pruefzeichen(zeichen: "nicht-gemessen", lesart: .pruefen,
                                    pruefzahl: nil).art, .nichtGemessen)
        XCTAssertEqual(Pruefzeichen(zeichen: "bestanden", lesart: .pruefen,
                                    pruefzahl: 0.93).zeile, "GROB GEPRÜFT · 0.93")
    }

    /// **«Nicht beurteilbar» hat sein eigenes Wort** (Entscheid 70, Blatt 16, 08.10.2026) —
    /// und wie jedes Zeichen ohne Urteil keine Zahl und keine Schwelle, auch wenn der Server
    /// sie schickt (unter 20 % Gebäudeanteil ist der Wert gemessen, aber nicht anwendbar).
    func testNichtBeurteilbarHatSeinWortUndKeineZahl() {
        let z = Pruefzeichen(zeichen: "nicht-beurteilbar", lesart: .pruefen, pruefzahl: 0.97,
                             schwelle: 0.65)
        XCTAssertEqual(z.art, .nichtBeurteilbar)
        XCTAssertEqual(z.zeile, "UNSICHER, BITTE ANSEHEN")
        XCTAssertEqual(z.zahl, .keine)
        XCTAssertNil(z.schwelle)
        XCTAssertEqual(Pruefzeichen.zeichenNichtBeurteilbar, "nicht-beurteilbar")
        // BEIM ENTWERFEN BLAU, wie bei «nicht gemessen»: dort wird kein Urteil gesprochen.
        XCTAssertEqual(Pruefzeichen(zeichen: "nicht-beurteilbar", lesart: .entwerfen,
                                    pruefzahl: 0.97).art, .entwurf)
        // DURCH DEN GANZEN WEG: Bytes → Mappe → Zeichen.
        let b = bild(#"{"zeichen": "nicht-beurteilbar", "score": 0.97, "schwelle": 0.65, "satz": "Nicht beurteilbar — das Haus füllt nur 17.9% des Bildes."}"#)
        XCTAssertEqual(b.pruefzeichen(b.vorgabeLesart).art, .nichtBeurteilbar)
        XCTAssertEqual(b.pruefzeichen(.pruefen).zeilen, ["UNSICHER, BITTE ANSEHEN"])
        // UND «NICHT GEMESSEN» BLEIBT, WAS ES WAR.
        XCTAssertEqual(Pruefzeichen(zeichen: "nicht-gemessen", lesart: .pruefen,
                                    pruefzahl: nil).art, .nichtGemessen)
        XCTAssertEqual(Pruefzeichen(urteil: .nichtGemessen, lesart: .pruefen,
                                    pruefzahl: nil).art, .nichtGemessen)
    }

    /// **Der Satz «Kein Standpunkt bestellt»** (Entscheid 73, Blatt 16, 08.10.2026) kommt aus
    /// seinem Feld — und ist eine Auskunft, kein Vorbehalt: Er steht nicht im Zeichen und
    /// geht nicht aufs geteilte Bild.
    func testDerStandpunktSatzKommtAusSeinemFeld() {
        let satz = "Kein Standpunkt bestellt — von Süden gerechnet."
        let b = bild(#"{"bild": "b.png", "zeichen": "bestanden", "score": 0.91, "standpunkt_vorgabe": ""#
                     + satz + #""}"#)
        XCTAssertEqual(b.standpunktVorgabe, satz)
        XCTAssertFalse(b.pruefzeichen(.pruefen).zeilen.joined().contains("Standpunkt"))
        XCTAssertTrue(b.pruefzeichen(.pruefen).vorbehalte.isEmpty, "kein Vorbehalt")
        for roh in [#"{"bild": "b.png"}"#, #"{"bild": "b.png", "standpunkt_vorgabe": null}"#,
                    #"{"bild": "b.png", "standpunkt_vorgabe": ""}"#,
                    #"{"bild": "b.png", "standpunkt_vorgabe": "  "}"#,
                    #"{"bild": "b.png", "standpunkt_vorgabe": {"kamera": "s"}}"#] {
            XCTAssertNil(bild(roh).standpunktVorgabe, roh)
        }
    }

    // ------------------------------------------------- der Vorbehalt aus Entscheid E24

    func testSkizzeNichtAngekommenGibtEinenSichtbarenVorbehalt() {
        let satz = "SKIZZE NICHT ANGEKOMMEN: z-image-turbo nimmt gemessen kein Ausgangsbild an."
        for u in urteile {
            for l in Bildlesart.allCases {
                let z = Pruefzeichen(urteil: u, lesart: l, pruefzahl: 0.93,
                                     hinweise: ["Ein anderer Hinweis.", satz])
                XCTAssertEqual(z.vorbehalte.count, 1, "\(u) \(l)")
                XCTAssertEqual(z.vorbehalte.first?.satz, satz)
                // SICHTBAR heisst: im Streifen, und darum auch im geteilten Bild.
                // ERST ZAEHLEN, DANN LESEN: Ein `zeilen[1]` ohne zweite Zeile brach den
                // ganzen Lauf ab statt diese eine Probe (Mutationsprobe, 22.09.2026).
                guard z.zeilen.count == 2 else {
                    XCTFail("kein Vorbehalt im Streifen: \(z.zeilen) (\(u), \(l))")
                    continue
                }
                XCTAssertTrue(z.zeilen[1].hasPrefix("SKIZZE NICHT ANGEKOMMEN"), z.zeilen[1])
                XCTAssertTrue(z.vorlesetext.contains(satz))
            }
        }
        // Und auch bei einem Zeichen, das die App nicht kennt.
        XCTAssertEqual(Pruefzeichen(zeichen: "neu", lesart: .pruefen, pruefzahl: nil,
                                    hinweise: [satz]).vorbehalte.count, 1)
    }

    func testOhneDenSatzKeinVorbehalt() {
        for h in [[], ["Ein anderer Hinweis."], ["Die Skizze ist nicht angekommen."]] {
            let z = Pruefzeichen(urteil: .bestanden, lesart: .pruefen, pruefzahl: 0.93,
                                 hinweise: h)
            XCTAssertTrue(z.vorbehalte.isEmpty, "\(h)")
            XCTAssertEqual(z.zeilen, ["GROB GEPRÜFT · 0.93"])
        }
    }

    /// Die Abschrift des festen Anfangs, **bewacht gegen den Server.** Der Satz steht in
    /// `src/aiimaging/kette.py`; fängt er dort anders an, sähe die App ihn nie.
    func testDerAnfangIstDerDesServers() throws {
        let wurzel = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let kette = wurzel.appendingPathComponent("src/aiimaging/kette.py")
        let text = try String(contentsOf: kette, encoding: .utf8)
        let marke = "HINWEIS_SKIZZE_NICHT_ANGEKOMMEN = ("
        guard let stelle = text.range(of: marke) else {
            return XCTFail("kette.py hat keinen HINWEIS_SKIZZE_NICHT_ANGEKOMMEN mehr")
        }
        let danach = text[stelle.upperBound...].drop(while: { $0.isWhitespace })
        XCTAssertTrue(danach.hasPrefix("\"" + Pruefzeichen.anfangSkizzeNichtAngekommen),
                      String(danach.prefix(60)))
    }

    // -------------------------------------------------------------- die Farben selbst

    /// **Vier Aussagen, vier Farben — und das unbekannte Zeichen heisst «kein Urteil».**
    ///
    /// Seit der Durchsicht vom 22.09.2026 trägt `.unbekannt` bewusst die Farbe von «nicht
    /// gemessen» (ein eigener Ton stand auf keinem Blatt). Was die beiden trennt, ist das
    /// Wort; was sie mit keinem Urteil verwechseln lässt, verbieten die Farben hier.
    func testKeineFarbeHeisstZweiDinge() {
        let aussagen: [Zeichenart] = [.bestanden, .durchgefallen, .nichtGemessen, .entwurf]
        XCTAssertEqual(Set(aussagen + [.unbekannt, .nichtBeurteilbar]), Set(Zeichenart.allCases),
                       "eine neue Art braucht hier ihren Platz")
        let raender = aussagen.map { $0.rand }
        XCTAssertEqual(Set(raender).count, raender.count, "\(raender.map { $0.hex })")
        let schriften = aussagen.map { $0.schrift }
        XCTAssertEqual(Set(schriften).count, schriften.count)
        // KEIN URTEIL SIEHT AUS WIE KEIN URTEIL — und wie nichts anderes.
        XCTAssertEqual(Zeichenart.unbekannt.rand, Zeichenart.nichtGemessen.rand)
        XCTAssertEqual(Zeichenart.unbekannt.schrift, Zeichenart.nichtGemessen.schrift)
        XCTAssertEqual(Zeichenart.unbekannt.gestrichelt, Zeichenart.nichtGemessen.gestrichelt)
        // «NICHT BEURTEILBAR» EBENSO (Blatt 16, 08.10.2026): Ton und Strich wie «nicht
        // gemessen», getrennt durch das Wort.
        XCTAssertEqual(Zeichenart.nichtBeurteilbar.rand, Zeichenart.nichtGemessen.rand)
        XCTAssertEqual(Zeichenart.nichtBeurteilbar.schrift, Zeichenart.nichtGemessen.schrift)
        XCTAssertEqual(Zeichenart.nichtBeurteilbar.gestrichelt, Zeichenart.nichtGemessen.gestrichelt)
        for art in [Zeichenart.bestanden, .durchgefallen, .entwurf] {
            XCTAssertNotEqual(Zeichenart.unbekannt.rand, art.rand, "\(art)")
            XCTAssertNotEqual(Zeichenart.nichtBeurteilbar.rand, art.rand, "\(art)")
        }
        // DAS WORT TRENNT: jede Art ihr eigenes, und «nicht geliefert» noch einmal eigens.
        let woerter = Zeichenart.allCases.map { $0.wort } + [Pruefzeichen.wortNichtGeliefert]
        XCTAssertEqual(Set(woerter).count, woerter.count, "\(woerter)")
        XCTAssertNotEqual(Pruefzeichen(zeichen: "neu", lesart: .pruefen, pruefzahl: nil).zeile,
                          Pruefzeichen(urteil: .nichtGemessen, lesart: .pruefen, pruefzahl: nil).zeile)
        XCTAssertNotEqual(Pruefzeichen(zeichen: "nicht-beurteilbar", lesart: .pruefen,
                                       pruefzahl: nil).zeile,
                          Pruefzeichen(zeichen: "nicht-gemessen", lesart: .pruefen,
                                       pruefzahl: nil).zeile)
        XCTAssertFalse(Set(raender).contains(Pruefzeichen.vorbehaltSchrift),
                       "ein Vorbehalt ist kein weiteres Urteil")
    }

    /// Nachgerechnet, nicht behauptet: Jedes Wort ist auf dem Streifen lesbar (WCAG 4.5),
    /// ob der Streifen über einem weissen oder einem schwarzen Bild liegt.
    func testJedesWortIstAufDemStreifenLesbar() {
        let weiss = Farbton(hex: "ffffff"), schwarz = Farbton(hex: "000000")
        for grund in [weiss, schwarz] {
            let streifen = Pruefzeichen.streifen.ueber(grund, deckung: Pruefzeichen.streifenDeckung)
            for art in Zeichenart.allCases {
                let k = Farbton.kontrast(art.schrift, streifen)
                XCTAssertGreaterThanOrEqual(k, 4.5, "\(art) auf \(streifen.hex): \(k)")
            }
            XCTAssertGreaterThanOrEqual(
                Farbton.kontrast(Pruefzeichen.vorbehaltSchrift, streifen), 4.5)
        }
    }

    func testJedeFarbeIstLesbarGeschrieben() {
        // `Farbton(hex:)` fällt bei einem Schreibfehler still auf Schwarz — hier fiele es auf.
        for art in Zeichenart.allCases {
            XCTAssertNotEqual(art.rand, Farbton(hex: "000000"), "\(art)")
            XCTAssertEqual(Farbton(hex: art.rand.hex), art.rand)
        }
    }

    // ------------------------------------------- was kein Urteil trägt (Durchsicht B)

    func testNichtGemessenUndUnbekanntSindGestrichelt() {
        // Die Durchsicht B (22.09.2026) fand `.unbekannt` gestrichelt, aber unbewacht.
        XCTAssertTrue(Zeichenart.nichtGemessen.gestrichelt)
        XCTAssertTrue(Zeichenart.unbekannt.gestrichelt,
                      "ein Zeichen, das die App nicht lesen kann, ist für sie kein Urteil")
        XCTAssertTrue(Zeichenart.nichtBeurteilbar.gestrichelt,
                      "gemessen, aber ohne Urteil — Strich wie «nicht gemessen» (Blatt 16)")
        for art in [Zeichenart.bestanden, .durchgefallen] {
            XCTAssertFalse(art.gestrichelt, "\(art)")
        }
        // Und am Bild aus der Mappe, nicht nur an der Art:
        for roh in [#"{"zeichen": "neu"}"#, #"{"zeichen": null}"#, #"{}"#,
                    #"{"zeichen": "nicht-beurteilbar"}"#] {
            XCTAssertTrue(bild(roh).pruefzeichen(.pruefen).art.gestrichelt, roh)
        }
    }

    // --------------------------------------------------- die Mappe, wie sie Bild für Bild kommt

    /// Ein Bildeintrag aus `GET /api/projekt`, **aus Bytes gelesen** — derselbe Weg wie in
    /// der App (`Mappenlage.lies`).
    private func bild(_ json: String) -> Mappenbild {
        let text = #"{"bilder": ["# + json + "]}"
        guard let lage = try? Mappenlage.lies(status: 200, daten: Data(text.utf8)),
              let erstes = lage.bilder?.first else {
            XCTFail("nicht lesbar: \(json)")
            return Mappenbild([:])
        }
        return erstes
    }

    func testEinFehlendesZeichenHeisstNichtGeliefertUndNieLeer() {
        for roh in [#"{"bild": "a.png", "score": 0.93}"#,
                    #"{"bild": "a.png", "zeichen": null, "score": 0.93}"#] {
            let b = bild(roh)
            XCTAssertNil(b.zeichen, roh)
            let z = b.pruefzeichen(.pruefen)
            XCTAssertEqual(z.art, .unbekannt, roh)
            XCTAssertEqual(z.zeile, "ZEICHEN NICHT GELIEFERT", roh)
            XCTAssertEqual(z.zahl, .keine, "ohne Zeichen keine Zahl: \(roh)")
            XCTAssertNil(z.schwelle, roh)
        }
        // GELIEFERT, ABER UNBEKANNT ist etwas anderes als nicht geliefert.
        XCTAssertEqual(bild(#"{"zeichen": ""}"#).zeichen, "")
        XCTAssertEqual(bild(#"{"zeichen": ""}"#).pruefzeichen(.pruefen).zeile, "ZEICHEN UNBEKANNT")
        XCTAssertEqual(bild(#"{"zeichen": true}"#).zeichen, "true")
        XCTAssertEqual(bild(#"{"zeichen": true}"#).pruefzeichen(.pruefen).zeile, "ZEICHEN UNBEKANNT")
    }

    func testDieZahlUndDieSchwelleKommenAusDerMappe() {
        let b = bild(#"{"bild": "a.png", "zeichen": "bestanden", "score": 0.934, "schwelle": 0.8}"#)
        XCTAssertEqual(b.pruefzeichen(.pruefen).zeile, "GROB GEPRÜFT · 0.93")
        XCTAssertEqual(b.pruefzeichen(.pruefen).schwelle, "0.80")
        let d = bild(#"{"zeichen": "durchgefallen", "score": 0, "schwelle": 0.8}"#)
        XCTAssertEqual(d.pruefzeichen(.pruefen).zeile, "DURCHGEFALLEN · 0.00",
                       "eine gemessene Null ist eine Zahl")
        // OHNE ZAHL KEINE SCHWELLE — auch wenn der Server eine schickt.
        let ohne = bild(#"{"zeichen": "bestanden", "score": null, "schwelle": 0.8}"#)
        XCTAssertEqual(ohne.pruefzeichen(.pruefen).zeile, "GROB GEPRÜFT · ohne Zahl")
        XCTAssertNil(ohne.pruefzeichen(.pruefen).schwelle)
        // Ein Wahrheitswert ist keine Zahl.
        XCTAssertNil(bild(#"{"zeichen": "bestanden", "score": true}"#).score)
    }

    /// **Die dritte Antwort:** Ohne Urteil zeigt das Prüfzeichen keine Zahl — auch wenn der
    /// Server eine liefert. Durch den ganzen Weg: Bytes → Mappe → Zeichen.
    func testOhneUrteilKeineZahlAuchWennDerServerEineSchickt() {
        let b = bild(#"{"zeichen": "nicht-gemessen", "score": 0.93, "schwelle": 0.8}"#)
        XCTAssertEqual(b.score, 0.93, "gelesen wird sie — gezeigt nicht")
        for l in Bildlesart.allCases {
            let z = b.pruefzeichen(l)
            XCTAssertEqual(z.zahl, .keine, "\(l)")
            XCTAssertNil(z.schwelle, "\(l)")
            XCTAssertFalse(z.zeilen.joined().contains(where: { $0.isNumber }), "\(z.zeilen)")
            XCTAssertFalse(z.vorlesetext.contains("0.93"), z.vorlesetext)
        }
    }

    func testEinEntwurfWirdAlsEntwurfGelesen() {
        let e = bild(#"{"zeichen": "nicht-gemessen", "entwurf": true, "score": 0.9, "satz": "Entwurf — nicht geprüft"}"#)
        XCTAssertEqual(e.vorgabeLesart, .entwerfen)
        XCTAssertEqual(e.pruefzeichen(e.vorgabeLesart).art, .entwurf)
        XCTAssertEqual(e.pruefzeichen(e.vorgabeLesart).zeile, "ENTWURF — NICHT GEPRÜFT")
        // Umgelegt auf Prüfen: nicht gemessen — und kein Blau, das der Server nie setzte.
        XCTAssertEqual(e.pruefzeichen(.pruefen).art, .nichtGemessen)
        for roh in [#"{"zeichen": "bestanden", "entwurf": false}"#,
                    #"{"zeichen": "nicht-gemessen"}"#,
                    #"{"zeichen": "nicht-gemessen", "entwurf": null}"#,
                    #"{"zeichen": "nicht-gemessen", "entwurf": 1}"#] {
            XCTAssertEqual(bild(roh).vorgabeLesart, .pruefen, roh)
        }
    }

    func testSkizzeNichtAngekommenKommtAusDemFeldDesServers() {
        let satz = "SKIZZE NICHT ANGEKOMMEN: z-image-turbo nimmt gemessen kein Ausgangsbild an (x). "
            + "Das Bild ist aus Tiefenkarte und Text gerechnet."
        let feld = #""skizze_nicht_angekommen": true, "skizze_hinweis": "\#(satz)""#
        for rest in [#""hinweise": ["\#(satz)"]"#, #""hinweise": null"#, #""hinweise": []"#] {
            let b = bild(#"{"zeichen": "durchgefallen", "score": 0.41, "#
                         + feld + ", " + rest + "}")
            let z = b.pruefzeichen(.pruefen)
            XCTAssertEqual(z.vorbehalte.count, 1, rest)
            XCTAssertEqual(z.vorbehalte.first?.satz, satz, rest)
            XCTAssertEqual(z.zeilen.count, 2, "\(z.zeilen)")
            XCTAssertEqual(z.zeile, "DURCHGEFALLEN · 0.41", "die Zahl steht trotzdem da")
        }
        // Gemeldet, aber ohne Satz: der Vorbehalt bleibt.
        let ohneSatz = bild(#"{"zeichen": "bestanden", "score": 0.9, "skizze_nicht_angekommen": true}"#)
        XCTAssertEqual(ohneSatz.pruefzeichen(.pruefen).vorbehalte.count, 1)
        // Angekommen, oder kein Skizzenbild: keiner.
        for roh in [#"{"zeichen": "bestanden", "skizze_nicht_angekommen": false, "hinweise": []}"#,
                    #"{"zeichen": "bestanden", "skizze_nicht_angekommen": null, "hinweise": null}"#] {
            XCTAssertTrue(bild(roh).pruefzeichen(.pruefen).vorbehalte.isEmpty, roh)
        }
    }

    /// **Die Unterlage aus dem Feld `vorher`** (Entscheid 17), aus Bytes gelesen: Ist das Feld
    /// da, steht ihr Name da; fehlt es oder ist es `null`, steht **nichts** — nicht
    /// geliefert, nicht «keine». Bis zum 23.09.2026 (Welle 2b) gab es das Feld nicht, und der
    /// Vergleich war im Produkt nie zu sehen.
    func testDieUnterlageKommtAusDemFeldVorher() {
        XCTAssertEqual(bild(#"{"bild": "b.png", "zeichen": "bestanden", "vorher": "a.png"}"#).vorher,
                       "a.png")
        XCTAssertEqual(bild(#"{"bild": "b.png", "vorher": "renders/k2 ansicht.png"}"#).vorher,
                       "renders/k2 ansicht.png", "der Name unverändert, auch mit Ordner und Leerzeichen")
        for roh in [#"{"bild": "b.png", "zeichen": "bestanden"}"#,
                    #"{"bild": "b.png", "vorher": null}"#,
                    #"{"bild": "b.png", "vorher": ""}"#,
                    #"{"bild": "b.png", "vorher": "  "}"#,
                    #"{"bild": "b.png", "vorher": 3}"#] {
            XCTAssertNil(bild(roh).vorher, roh)
        }
        // Die Unterlage ändert am Zeichen nichts: Sie trägt kein Urteil über dieses Bild.
        let mit = bild(#"{"zeichen": "bestanden", "score": 0.9, "vorher": "a.png"}"#)
        let ohne = bild(#"{"zeichen": "bestanden", "score": 0.9}"#)
        XCTAssertEqual(mit.pruefzeichen(.pruefen), ohne.pruefzeichen(.pruefen))
    }

    /// **Ein Hinweis, den die App nicht kennt, kommt ungekürzt an** — etwa der, den der
    /// Server seit dem 22.09.2026 setzt, wenn er die Unterlage auf ein anderes
    /// Seitenverhältnis streckt. Er wird kein Vorbehalt (den erkennt nur der feste Anfang),
    /// und er wird nicht abgeschnitten: Die Bildansicht zeigt `hinweise` Wort für Wort.
    func testEinNeuerHinweisKommtUngekuerztAn() throws {
        let satz = "UNTERLAGE GESTRECKT: Die Unterlage war 1024 × 768, das Bild ist 1024 × 1024; "
            + "sie wurde für das Bildmodell gestreckt, Proportionen im Ergebnis mit Vorsicht lesen. "
            + String(repeating: "Und noch ein langer Nachsatz. ", count: 12)
        let objekt: [String: JSONWert] = ["zeichen": .text("bestanden"), "score": .zahl(0.9),
                                          "hinweise": .liste([.text(satz), .text("Zweiter.")])]
        let daten = try JSONWert.objekt(["bilder": .liste([.objekt(objekt)])]).daten()
        let b = try Mappenlage.lies(status: 200, daten: daten).bilder?.first
        XCTAssertEqual(b?.hinweise, [satz, "Zweiter."], "unverändert, in der Reihenfolge des Servers")
        XCTAssertEqual(b?.pruefzeichen(.pruefen).vorbehalte, [], "ein fremder Satz ist kein Vorbehalt")
        XCTAssertEqual(b?.pruefzeichen(.pruefen).zeile, "GROB GEPRÜFT · 0.90")
    }

    /// Der Kopf des Vorbehalts ist das, was in der zugeklappten Kachel steht — er muss der
    /// feste Anfang sein und im kurzen Wort vorne stehen, sonst sagt die zugeklappte
    /// Kachel etwas anderes als die aufgeklappte.
    func testDerKopfDesVorbehaltsIstDerFesteAnfang() {
        let z = Pruefzeichen(urteil: .bestanden, lesart: .pruefen, pruefzahl: 0.9,
                             hinweise: ["SKIZZE NICHT ANGEKOMMEN: x"])
        guard let v = z.vorbehalte.first else { return XCTFail("kein Vorbehalt") }
        XCTAssertEqual(v.kopf, Pruefzeichen.anfangSkizzeNichtAngekommen)
        XCTAssertTrue(v.kurz.hasPrefix(v.kopf), v.kurz)
    }

    func testDieMappeTraegtStandnummerSkizzenUndReihe() throws {
        let antwort = #"""
        {"name": "Testkörper", "stand_nr": 12,
         "bilder": [
           {"bild": "a.png", "zeichen": "bestanden", "titel": "  ",
            "variantengruppe": {"id": "g1", "art": "startwerte", "nummer": 2, "von": 3, "seed": 43}},
           {"bild": "b.png", "zeichen": "nicht-gemessen", "titel": "Attika",
            "variantengruppe": {"id": "g2", "art": "ebenen", "nummer": 1, "von": 2, "skizze": "s1.png"}}],
         "skizzen": [
           {"skizze": "s1.png", "stand": "offen", "titel": null, "bemerkung": "Ebene 1"},
           {"skizze": "s2.png", "stand": "gerechnet", "ergebnis": "b.png", "titel": "Zwei"},
           {"skizze": "s3.png", "stand": "schwebend"}]}
        """#
        let lage = try Mappenlage.lies(status: 200, daten: Data(antwort.utf8))
        XCTAssertEqual(lage.standNr, 12)
        XCTAssertEqual(lage.name, "Testkörper")
        XCTAssertEqual(lage.bilder?.count, 2)
        XCTAssertEqual(lage.bilderLage, .gelesen)
        XCTAssertEqual(lage.skizzenLage, .gelesen)
        XCTAssertNil(lage.listensatz, "beide Listen gelesen — nichts zu sagen")
        XCTAssertNil(lage.bilder?[0].titel, "ein leerer Name ist kein Name")
        XCTAssertEqual(lage.bilder?[1].titel, "Attika")
        let g = lage.bilder?[0].variantengruppe
        XCTAssertEqual(g?.id, "g1")
        XCTAssertEqual(g?.art, "startwerte")
        XCTAssertEqual(g?.nummer, 2)
        XCTAssertEqual(g?.von, 3)
        XCTAssertEqual(g?.seed, 43)
        XCTAssertEqual(lage.bilder?[1].variantengruppe?.skizze, "s1.png")
        XCTAssertEqual(lage.skizzen?.map { $0.stand }, [.offen, .gerechnet, nil],
                       "ein unbekannter Stand wird nicht zu «offen»")
        XCTAssertEqual(lage.skizzen?[1].ergebnis, "b.png")
        XCTAssertEqual(lage.skizzen?[1].titel, "Zwei")

        // NICHT GELIEFERT IST NICHT LEER.
        let ohne = try Mappenlage.lies(status: 200, daten: Data(#"{"name": "x"}"#.utf8))
        XCTAssertNil(ohne.bilder)
        XCTAssertNil(ohne.skizzen)
        XCTAssertNil(ohne.standNr)
        XCTAssertEqual(ohne.bilderLage, .nichtGeliefert)
        XCTAssertEqual(ohne.skizzenLage, .nichtGeliefert)
        XCTAssertThrowsError(try Mappenlage.lies(
            status: 404, daten: Data(#"{"fehler": "Kein Projekt."}"#.utf8))) { f in
            XCTAssertEqual((f as? Serverfehler)?.satz, "Kein Projekt.")
        }
    }

    // ------------------------------------------- Listen ganz oder gar nicht (23.09.2026)

    private func lage(_ json: String) throws -> Mappenlage {
        try Mappenlage.lies(status: 200, daten: Data(json.utf8))
    }

    /// **Ein Bild, das kein Objekt ist, macht die ganze Bilderliste `nil`** — nicht eine
    /// Mappe mit einem Bild weniger. Bis zum 23.09.2026 fiel es still weg, und die Mappe
    /// zeigte drei Bilder, wo der Server vier schickte.
    func testEinUnlesbarerEintragMachtDieBilderlisteNil() throws {
        let a = #"{"bild": "a.png", "zeichen": "bestanden"}"#
        for fremd in ["\"b.png\"", "7", "null", "[\(a)]"] {
            let l = try lage(#"{"bilder": ["# + a + ", " + fremd + #"], "skizzen": []}"#)
            XCTAssertNil(l.bilder, fremd)
            XCTAssertEqual(l.bilderLage, .nichtLesbar, fremd)
            XCTAssertEqual(l.skizzen, [], "die andere Liste bleibt gelesen: \(fremd)")
            XCTAssertEqual(l.skizzenLage, .gelesen, fremd)
        }
        let keineListe = try lage(#"{"bilder": "a.png"}"#)
        XCTAssertNil(keineListe.bilder)
        XCTAssertEqual(keineListe.bilderLage, .nichtLesbar, "da, aber keine Liste")
        let leer = try lage(#"{"bilder": []}"#)
        XCTAssertEqual(leer.bilder, [])
        XCTAssertEqual(leer.bilderLage, .gelesen)
        XCTAssertEqual(try lage(#"{"bilder": null}"#).bilderLage, .nichtGeliefert)
    }

    /// Dasselbe für die Skizzenliste der Mappe.
    func testEinUnlesbarerEintragMachtDieSkizzenlisteNil() throws {
        let s1 = #"{"skizze": "s1.png", "stand": "offen"}"#
        for fremd in ["\"s2.png\"", "3", "null", "true"] {
            let l = try lage(#"{"bilder": [], "skizzen": ["# + s1 + ", " + fremd + "]}")
            XCTAssertNil(l.skizzen, fremd)
            XCTAssertEqual(l.skizzenLage, .nichtLesbar, fremd)
            XCTAssertEqual(l.bilder, [], "die andere Liste bleibt gelesen: \(fremd)")
        }
        let gelesen = try lage(#"{"skizzen": ["# + s1 + ", " + s1 + "]}")
        XCTAssertEqual(gelesen.skizzen?.count, 2)
        XCTAssertEqual(gelesen.skizzenLage, .gelesen)
    }

    /// **Ein Hinweis, der kein Text ist, macht die Hinweise `nil`** — mit der Lage
    /// `nichtLesbar`, damit die Bildansicht «nicht lesbar» sagt und nicht «nicht gemessen».
    func testEinUnlesbarerEintragMachtDieHinweiseNil() {
        for fremd in ["7", "null", "{}", "[\"x\"]"] {
            let b = bild(#"{"bild": "a.png", "hinweise": ["Erster.", "# + fremd + "]}")
            XCTAssertNil(b.hinweise, fremd)
            XCTAssertEqual(b.hinweiseLage, .nichtLesbar, fremd)
        }
        let keineListe = bild(#"{"bild": "a.png", "hinweise": "Erster."}"#)
        XCTAssertNil(keineListe.hinweise)
        XCTAssertEqual(keineListe.hinweiseLage, .nichtLesbar)
        let nichtGemessen = bild(#"{"bild": "a.png", "hinweise": null}"#)
        XCTAssertNil(nichtGemessen.hinweise)
        XCTAssertEqual(nichtGemessen.hinweiseLage, .nichtGeliefert, "null heisst nicht gemessen")
        XCTAssertEqual(bild(#"{"bild": "a.png"}"#).hinweiseLage, .nichtGeliefert)
        let ohneHinweis = bild(#"{"bild": "a.png", "hinweise": []}"#)
        XCTAssertEqual(ohneHinweis.hinweise, [])
        XCTAssertEqual(ohneHinweis.hinweiseLage, .gelesen)
        let zwei = bild(#"{"bild": "a.png", "hinweise": ["Erster.", "Zweiter."]}"#)
        XCTAssertEqual(zwei.hinweise, ["Erster.", "Zweiter."])
        XCTAssertEqual(zwei.hinweiseLage, .gelesen)
    }

    /// **Drei Lagen, drei Sätze** im Kopf der Mappe: nicht geliefert, nicht lesbar, gelesen.
    /// Eine nicht lesbare Liste sagt nie dasselbe wie eine fehlende oder eine leere.
    func testDieMappeSagtNichtLesbarUndNichtLeer() throws {
        let a = #"{"bild": "a.png"}"#
        let s1 = #"{"skizze": "s1.png"}"#
        let fehlt = try lage(#"{"skizzen": []}"#).listensatz
        let unlesbar = try lage(#"{"bilder": [\#(a), 1], "skizzen": []}"#).listensatz
        let leer = try lage(#"{"bilder": [], "skizzen": []}"#).listensatz
        XCTAssertEqual(fehlt, "Die HomeStation hat keine Bilderliste mitgeschickt. "
                       + Mappenlage.vorigerStandSatz)
        XCTAssertTrue(unlesbar?.contains("Bilderliste der Mappe ist nicht lesbar") == true,
                      unlesbar ?? "kein Satz")
        XCTAssertNotEqual(unlesbar, fehlt)
        XCTAssertNil(leer, "leer ist gelesen: kein Satz, die Mappe zeigt dann keine Bilder")

        let skizzenUnlesbar = try lage(#"{"bilder": [], "skizzen": [\#(s1), 1]}"#).listensatz
        XCTAssertTrue(skizzenUnlesbar?.contains("Skizzenliste der Mappe ist nicht lesbar") == true,
                      skizzenUnlesbar ?? "kein Satz")
        XCTAssertNil(try lage(#"{"bilder": []}"#).listensatz,
                     "eine fehlende Skizzenliste sagt die Skizzenliste selbst («keine "
                     + "Skizzenliste mitgeschickt», `skizzenlistensatz`)")
        // Beide nicht lesbar: beide Sätze, keiner verdrängt den anderen.
        let beide = try lage(#"{"bilder": [1], "skizzen": [2]}"#).listensatz ?? ""
        XCTAssertTrue(beide.contains("Bilderliste") && beide.contains("Skizzenliste"), beide)
    }

    /// **Der Satz zur Bilderliste behauptet kein leeres Band.** Die App lässt bei fehlender
    /// oder nicht lesbarer Bilderliste das Band stehen (`ladeMappe`); bis zum 23.09.2026 sagte
    /// der Satz trotzdem «keines gezeigt, auch nicht die übrigen», während die Bilder des
    /// früheren Ladens sichtbar blieben. Geprüft ist der Satz, nicht das Band (App-Schicht).
    func testDerBildersatzBehauptetKeinLeeresBand() throws {
        // EIN GUELTIGES BILD UND EIN UNGUELTIGER EINTRAG: dass `a` allein gelesen wird,
        // steht hier fest, damit die Liste wirklich an der `1` scheitert und nicht an `a`.
        let a = #"{"bild": "a.png"}"#
        XCTAssertEqual(try lage(#"{"bilder": [\#(a)], "skizzen": []}"#).bilder?.count, 1)
        let saetze = [try lage(#"{"bilder": [\#(a), 1], "skizzen": []}"#).listensatz,
                      try lage(#"{"bilder": "a.png", "skizzen": []}"#).listensatz,
                      try lage(#"{"skizzen": []}"#).listensatz,
                      try lage(#"{"bilder": null, "skizzen": []}"#).listensatz]
        for satz in saetze {
            let s = satz ?? ""
            XCTAssertTrue(s.contains(Mappenlage.vorigerStandSatz), s)
            XCTAssertFalse(s.contains("keines gezeigt"), s)
        }
        XCTAssertTrue(Mappenlage.vorigerStandSatz.contains("vorigen Stand"))
        // Eine gelesene Liste ersetzt das Band — dann ist vom vorigen Stand nicht die Rede.
        XCTAssertNil(try lage(#"{"bilder": [], "skizzen": []}"#).listensatz)
        let nurSkizzen = try lage(#"{"bilder": [], "skizzen": [1]}"#).listensatz ?? ""
        XCTAssertFalse(nurSkizzen.contains(Mappenlage.vorigerStandSatz), nurSkizzen)
    }

    /// **«Nicht lesbar» hat zwei Ursachen, und der Satz stimmt für beide** — für eine Liste
    /// mit einem Eintrag in fremder Form und für ein Feld, das gar keine Liste ist. Bis zur
    /// Durchsicht vom 23.09.2026 sagte der Satz in beiden Fällen «Mindestens ein Eintrag hat
    /// nicht die Form eines Bildes», und dieser Test segnete ihn für `"bilder": "a.png"` ab —
    /// wo es keinen Eintrag gibt. Geprüft über den Produktweg (`Mappenlage.lies`).
    func testDerHinweissatzNenntBeideUrsachen() {
        let satz = Mappenbild.hinweiseUnlesbarSatz
        XCTAssertTrue(satz.contains("keine Liste"), satz)
        XCTAssertTrue(satz.contains("oder mindestens ein Eintrag"), satz)
        XCTAssertFalse(satz.contains("hat Hinweise geschickt"), satz)
    }

    func testNichtLesbarSagtBeideUrsachen() throws {
        let a = #"{"bild": "a.png"}"#
        let s1 = #"{"skizze": "s1.png"}"#
        // BILDER: ein Eintrag in fremder Form, und keine Liste.
        let bildEintrag = try lage(#"{"bilder": [\#(a), 1], "skizzen": []}"#)
        let bildKeineListe = try lage(#"{"bilder": "a.png", "skizzen": []}"#)
        for l in [bildEintrag, bildKeineListe] {
            XCTAssertEqual(l.bilderLage, .nichtLesbar)
            let satz = l.listensatz ?? ""
            XCTAssertTrue(satz.contains("keine Liste"), satz)
            XCTAssertTrue(satz.contains("oder mindestens ein Eintrag"), satz)
            XCTAssertFalse(satz.contains("nicht lesbar: Mindestens ein Eintrag"), satz)
        }
        XCTAssertEqual(bildEintrag.listensatz, bildKeineListe.listensatz,
                       "die Lage sagt nicht, welche Ursache — also sagt der Satz beide")
        // SKIZZEN: dasselbe.
        let skizzeEintrag = try lage(#"{"bilder": [], "skizzen": [\#(s1), 1]}"#)
        let skizzeKeineListe = try lage(#"{"bilder": [], "skizzen": "s1.png"}"#)
        for l in [skizzeEintrag, skizzeKeineListe] {
            XCTAssertEqual(l.skizzenLage, .nichtLesbar)
            let satz = l.listensatz ?? ""
            XCTAssertTrue(satz.contains("keine Liste"), satz)
            XCTAssertTrue(satz.contains("oder mindestens ein Eintrag"), satz)
            XCTAssertTrue(satz.contains("Form einer Skizze"), satz)
            XCTAssertFalse(satz.contains("nicht lesbar. Mindestens ein Eintrag"), satz)
            XCTAssertFalse(satz.contains("die übrigen"), "bei keiner Liste gibt es keine übrigen")
        }
        XCTAssertEqual(skizzeEintrag.listensatz, skizzeKeineListe.listensatz)
        // Eine gelesene Liste bekommt keinen Ursachensatz.
        XCTAssertNil(try lage(#"{"bilder": [\#(a)], "skizzen": [\#(s1)]}"#).listensatz)
    }

    /// **Kopf und Skizzenliste sagen dasselbe Wort.** Bis zum 23.09.2026 sagte die
    /// Skizzenliste bei jeder fehlenden Liste «nicht geladen», der Kopf der Mappe bei einer
    /// nicht lesbaren «nicht lesbar» — zwei Sätze zum selben Zustand. Jetzt liest die Liste
    /// die Lage, und ihr Satz ist der Anfang des Kopfsatzes.
    func testKopfUndSkizzenlisteSagenDasselbeWort() throws {
        let kopf = try lage(#"{"bilder": [], "skizzen": [{"skizze": "s1.png"}, 1]}"#)
        XCTAssertEqual(kopf.skizzenLage, .nichtLesbar)
        let liste = Mappenlage.skizzenlistensatz(kopf.skizzenLage)
        XCTAssertTrue(liste.contains("nicht lesbar"), liste)
        XCTAssertTrue(kopf.listensatz?.hasPrefix(liste) == true, kopf.listensatz ?? "kein Satz")

        // DREI LAGEN OHNE LISTE, DREI SAETZE — und nur die nicht lesbare sagt «nicht lesbar».
        let geliefertNicht = Mappenlage.skizzenlistensatz(.nichtGeliefert)
        let nieGeladen = Mappenlage.skizzenlistensatz(nil)
        XCTAssertEqual(Set([liste, geliefertNicht, nieGeladen]).count, 3)
        for satz in [geliefertNicht, nieGeladen] {
            XCTAssertFalse(satz.contains("nicht lesbar"), satz)
        }
        XCTAssertTrue(geliefertNicht.contains("keine Skizzenliste mitgeschickt"), geliefertNicht)
        XCTAssertTrue(nieGeladen.contains("nicht geladen"), nieGeladen)
        // KEINER SAGT «LEER»: Das sagt die Liste nur bei einer gelesenen leeren.
        for lage in [Listenlage.nichtLesbar, .nichtGeliefert, .gelesen, nil] {
            let satz = Mappenlage.skizzenlistensatz(lage)
            XCTAssertFalse(satz.contains("Keine Skizze"), satz)
            XCTAssertFalse(satz.isEmpty)
        }
        XCTAssertEqual(Mappenlage.skizzenlistensatz(.gelesen), nieGeladen,
                       "gelesen ohne Liste erfindet nichts")
    }

    // --------------------------------------------------- der Satz zur Unterlage (23.09.2026)

    /// `unterlage_hinweis` wird gelesen — **da oder fehlt**, und ein leerer Satz ist keiner.
    func testDerSatzZurUnterlageKommtAusSeinemFeld() {
        let satz = "gestreckt: Die Skizze ist 4:3, das Bild 1:1; sie wurde gestreckt."
        XCTAssertEqual(bild(#"{"bild": "b.png", "unterlage_hinweis": ""# + satz + #""}"#)
                        .unterlageHinweis, satz)
        for roh in [#"{"bild": "b.png"}"#, #"{"bild": "b.png", "unterlage_hinweis": null}"#,
                    #"{"bild": "b.png", "unterlage_hinweis": ""}"#,
                    #"{"bild": "b.png", "unterlage_hinweis": "  "}"#,
                    #"{"bild": "b.png", "unterlage_hinweis": 3}"#] {
            XCTAssertNil(bild(roh).unterlageHinweis, roh)
            XCTAssertNil(bild(roh).unterlageHinweisEigens, roh)
        }
    }

    /// **Bei `hinweise: null` trägt `unterlage_hinweis` den Satz allein** — der Server hängt
    /// ihn dann nicht an (`_hinweise_zum_bild`). Die Bildansicht zeigt ihn trotzdem, und die
    /// Hinweise bleiben «nicht gemessen».
    func testDerSatzZurUnterlageStehtAuchOhneHinweise() {
        let satz = "ohne Unterlage, auf Grau gerechnet."
        let b = bild(#"{"bild": "b.png", "hinweise": null, "unterlage_hinweis": ""# + satz + #""}"#)
        XCTAssertNil(b.hinweise, "die Hinweise bleiben nicht gemessen")
        XCTAssertEqual(b.hinweiseLage, .nichtGeliefert)
        XCTAssertEqual(b.unterlageHinweisEigens, satz)
        let unlesbar = bild(#"{"bild": "b.png", "hinweise": [1], "unterlage_hinweis": ""#
                            + satz + #""}"#)
        XCTAssertEqual(unlesbar.unterlageHinweisEigens, satz, "auch neben nicht lesbaren Hinweisen")
    }

    /// **Kein Doppel:** Steht der Satz schon unter den Hinweisen (so hängt ihn der Server an,
    /// wortgleich), gibt es ihn nicht ein zweites Mal. Steht dort ein anderer, kommt er.
    func testDerSatzZurUnterlageStehtNichtZweimal() {
        let satz = "gestreckt: Die Skizze wurde gestreckt."
        let drin = bild(#"{"bild": "b.png", "hinweise": ["Erster.", ""# + satz
                        + #""], "unterlage_hinweis": ""# + satz + #""}"#)
        XCTAssertEqual(drin.hinweise, ["Erster.", satz])
        XCTAssertEqual(drin.unterlageHinweis, satz, "gelesen ist er trotzdem")
        XCTAssertNil(drin.unterlageHinweisEigens, "aber nicht ein zweites Mal gezeigt")
        let daneben = bild(#"{"bild": "b.png", "hinweise": ["Erster."], "unterlage_hinweis": ""#
                           + satz + #""}"#)
        XCTAssertEqual(daneben.unterlageHinweisEigens, satz)
        let leer = bild(#"{"bild": "b.png", "hinweise": [], "unterlage_hinweis": ""# + satz + #""}"#)
        XCTAssertEqual(leer.unterlageHinweisEigens, satz)
    }

    // ------------------------------------------------------- Rechnen lassen, Namen geben

    private func rumpf(_ a: Anfrage) -> [String: JSONWert] {
        guard let d = a.rumpf, let o = (try? JSONWert.lies(d))?.alsObjekt else {
            XCTFail("kein Rumpf")
            return [:]
        }
        return o
    }

    func testDieBestellungTraegtDieLesart() throws {
        for l in Bildlesart.allCases {
            let a = try Rechenbestellung.skizze("s1.png", anweisung: "höher")
                .anfrage(lesart: l, ordner: "/m", anmeldung: nil)
            XCTAssertEqual(a.weg, Wege.rechneSkizze)
            XCTAssertEqual(rumpf(a)["skizze"], .text("s1.png"))
            XCTAssertEqual(rumpf(a)["anweisung"], .text("höher"))
            XCTAssertEqual(rumpf(a)["entwurf"], .wahrheit(l == .entwerfen))
            XCTAssertEqual(rumpf(a)["ordner"], .text("/m"))
        }
    }

    func testDieEbenenReiheGehtAlsListe() throws {
        let a = try Rechenbestellung.ebenenreihe(["s1.png", "s2.png"], anweisung: nil)
            .anfrage(lesart: .entwerfen, ordner: nil, anmeldung: nil)
        XCTAssertEqual(a.weg, Wege.rechneSkizze)
        XCTAssertEqual(rumpf(a)["skizze"], .liste([.text("s1.png"), .text("s2.png")]))
        XCTAssertNil(rumpf(a)["anweisung"], "ohne Anweisung gilt drüben die Bemerkung")
        XCTAssertNil(rumpf(a)["varianten"], "Startwert-Reihen gibt es nur für das Modell")
    }

    func testDreiStartwerteGehenAnRechneMitVarianten() throws {
        for l in Bildlesart.allCases {
            let a = try Rechenbestellung.startwerte
                .anfrage(lesart: l, ordner: nil, anmeldung: Anmeldung(benutzer: "u", kennwort: "k"))
            XCTAssertEqual(a.weg, Wege.rechne)
            XCTAssertEqual(rumpf(a)["varianten"], .ganz(3),
                           "drei Varianten, so viele wie die Mappe nebeneinander zeigt")
            XCTAssertEqual(rumpf(a)["entwurf"], .wahrheit(l == .entwerfen))
            XCTAssertNil(rumpf(a)["ordner"])
            XCTAssertNotNil(a.kopfzeilen["Authorization"])
        }
        XCTAssertEqual(Rechenbestellung.reihenlaenge, Ebenenstapel.hoechstensVarianten)
    }

    private func quittung(_ status: Int, _ json: String,
                          _ art: (Int, Data) -> Handlungsquittung) -> Handlungsquittung {
        art(status, Data(json.utf8))
    }

    func testEineQuittungHatVierAusgaengeUndEinerIstUngewiss() {
        let rechnen = Handlungsquittung.rechnen(status:daten:)
        XCTAssertEqual(quittung(200, #"{"gestartet": true, "entwurf": false}"#, rechnen).ausgang,
                       .angenommen)
        XCTAssertTrue(quittung(200, #"{"gestartet": true, "entwurf": true}"#, rechnen).satz
                        .contains("ohne Geometrieprüfung"))
        // ERFOLG NUR, WENN ER DASTEHT.
        XCTAssertEqual(quittung(200, #"{}"#, rechnen).ausgang, .ungewiss)
        XCTAssertEqual(quittung(200, #"{"gestartet": 1}"#, rechnen).ausgang, .ungewiss)
        XCTAssertEqual(quittung(200, "kaputt", rechnen).ausgang, .ungewiss)
        let schon = quittung(400, #"{"fehler": "Es läuft schon einer."}"#, rechnen)
        XCTAssertEqual(schon.ausgang, .abgelehnt)
        XCTAssertEqual(schon.satz, "Es läuft schon einer.", "der Satz des Servers, unverändert")

        let ab = quittung(200, #"{"abbruch_verlangt": true, "satz": "Abbruch verlangt. X."}"#,
                          Handlungsquittung.abbrechen(status:daten:))
        XCTAssertEqual(ab, Handlungsquittung(ausgang: .angenommen, satz: "Abbruch verlangt. X."))
        XCTAssertEqual(quittung(400, #"{"fehler": "Es läuft gerade kein Lauf."}"#,
                                Handlungsquittung.abbrechen(status:daten:)).ausgang, .abgelehnt)

        let name = Handlungsquittung.benennen(status:daten:)
        XCTAssertEqual(quittung(200, #"{"benannt": true, "stand_nr": 13}"#, name).ausgang, .angenommen)
        XCTAssertEqual(quittung(400, #"{"fehler": "Kollision. Die Seite neu laden zeigt den neuen Stand."}"#,
                                name).ausgang, .abgelehnt)

        let still = Handlungsquittung.ohneAntwort(grund: "Die Verbindung ist abgerissen.")
        XCTAssertEqual(still.ausgang, .ungewiss, "keine Antwort ist kein Nein")
        XCTAssertTrue(still.satz.hasPrefix("Die Verbindung ist abgerissen."))
    }

    /// **Die Auswahl der Ebenen-Reihe bleibt stehen, ausser die HomeStation nahm sie an**
    /// (Durchsicht der Verdrahtung, 22.09.2026: sie wurde gleich nach dem Tippen geleert,
    /// auch bei einer Ablehnung). Gelesen über denselben Weg wie in der App: Antwortbytes →
    /// `Handlungsquittung.rechnen` → `Rechenbestellung.reihe(_:nach:)`.
    func testDieReiheBleibtStehenAusserSieWurdeAngenommen() {
        let reihe = ["s1.png", "s2.png", "s3.png"]
        let rechnen = Handlungsquittung.rechnen(status:daten:)
        let angenommen = quittung(200, #"{"gestartet": true, "entwurf": false}"#, rechnen)
        XCTAssertEqual(Rechenbestellung.reihe(reihe, gesendet: reihe, nach: angenommen), [])
        let stehen: [(String, Handlungsquittung)] = [
            ("abgelehnt", quittung(400, #"{"fehler": "Es läuft schon einer."}"#, rechnen)),
            ("ungewiss, ohne Bestätigung", quittung(200, #"{}"#, rechnen)),
            ("ungewiss, unlesbar", quittung(200, "kaputt", rechnen)),
            ("ungewiss, keine Antwort", Handlungsquittung.ohneAntwort(grund: "Abgerissen.")),
            ("nicht gesendet", Handlungsquittung(ausgang: .nichtGesendet, satz: "Nicht gekoppelt.")),
        ]
        for (fall, q) in stehen {
            XCTAssertEqual(Rechenbestellung.reihe(reihe, gesendet: reihe, nach: q), reihe, fall)
        }
    }

    /// **Geleert wird nur die Auswahl, die hinausging** (Durchsicht vom 23.09.2026): Wer
    /// während der Bestellung neu wählt, behält die neue Wahl, auch wenn die alte angenommen
    /// wurde.
    func testEineInzwischenGeaenderteReiheBleibtStehen() {
        let rechnen = Handlungsquittung.rechnen(status:daten:)
        let angenommen = quittung(200, #"{"gestartet": true, "entwurf": false}"#, rechnen)
        let gesendet = ["s1.png", "s2.png"]
        for (fall, jetzt) in [("eine dazu", ["s1.png", "s2.png", "s3.png"]),
                              ("eine weg", ["s1.png"]),
                              ("neu gewählt", ["s4.png", "s5.png"]),
                              ("andere Folge", ["s2.png", "s1.png"]),
                              ("ganz abgewählt", [String]())] {
            XCTAssertEqual(Rechenbestellung.reihe(jetzt, gesendet: gesendet, nach: angenommen),
                           jetzt, fall)
        }
        XCTAssertEqual(Rechenbestellung.reihe(gesendet, gesendet: gesendet, nach: angenommen), [],
                       "unverändert und angenommen: geleert")
    }

    // ------------------------------------------------- die Farbtöne gegen das Blatt

    /// **Die Abschrift des Blatts «Die Zeichen» (und «Main»), Stand 22.09.2026.** Ändert
    /// jemand einen Ton im Kern, fällt diese Probe; ändert sich das Blatt, wird diese Liste
    /// nachgezogen — in derselben Sitzung.
    func testJederFarbtonStehtSoAufDemBlatt() {
        // JEDE ART STEHT AUF DEM BLATT, ohne Ausnahme (Durchsicht vom 22.09.2026: der Ton
        // von «Zeichen unbekannt» stand auf keinem). Eine neue Art ohne Eintrag fällt hier.
        let artenAufDemBlatt: [Zeichenart: (String, String)] = [
            .bestanden: ("Die drei Antworten: bestanden", "#4ea373"),
            .durchgefallen: ("Die drei Antworten: durchgefallen", "#e2776f"),
            .nichtGemessen: ("Die drei Antworten: nicht gemessen", "#c8a53f"),
            .entwurf: ("Nur für den Stift: Entwurf", "#6fb3d2"),
            // Blatt «Die Zeichen», Abschnitt «Wie die Zeichen am Bild sitzen: Zeichen unbekannt»
            // (nachgezogen 23.09.2026): der Ton von «nicht gemessen», gestrichelt.
            .unbekannt: ("Die drei Antworten: nicht gemessen", "#c8a53f"),
            // Blatt 16 «Sätze am Bild», Teil B, «Und das Zeichen» (Entscheid 70, 08.10.2026):
            // «NICHT BEURTEILBAR», 2 px gestrichelt in #c8a53f — «Ton und Strich wie nicht
            // gemessen, getrennt durch das Wort».
            .nichtBeurteilbar: ("Sätze am Bild: Und das Zeichen — nicht beurteilbar", "#c8a53f"),
        ]
        for art in Zeichenart.allCases {
            guard let (stelle, hex) = artenAufDemBlatt[art] else {
                XCTFail("\(art) steht auf keinem Blatt")
                continue
            }
            XCTAssertEqual(art.rand.hex, hex, "\(art) — \(stelle)")
        }
        let blatt: [(String, Farbton, String)] = [
            ("Grund", Blattfarbe.grund, "#14161a"),
            ("Feld", Blattfarbe.feld, "#1c1f26"),
            ("Leiste", Blattfarbe.leiste, "#16191e"),
            ("Bühne", Blattfarbe.buehne, "#101317"),
            ("Linie", Blattfarbe.linie, "#2b3038"),
            ("Schrift", Blattfarbe.schrift, "#e6e8ec"),
            ("Leise", Blattfarbe.leise, "#9aa2ae"),
            ("gewählt Rand", Blattfarbe.gewaehltRand, "#4ea373"),
            ("gewählt Grund", Blattfarbe.gewaehltGrund, "#223028"),
            ("gewählt Schrift", Blattfarbe.gewaehltSchrift, "#a7dec0"),
            ("Kachel", Blattfarbe.kachel, "#14181b"),
            ("Lücke", Blattfarbe.luecke, "#0e1013"),
            ("bestanden", Zeichenart.bestanden.rand, "#4ea373"),
            ("bestanden, Schrift", Zeichenart.bestanden.schrift, "#8fd4ac"),
            ("durchgefallen", Zeichenart.durchgefallen.rand, "#e2776f"),
            ("nicht gemessen", Zeichenart.nichtGemessen.rand, "#c8a53f"),
            ("nicht beurteilbar (Blatt 16)", Zeichenart.nichtBeurteilbar.rand, "#c8a53f"),
            ("Entwurf", Zeichenart.entwurf.rand, "#6fb3d2"),
            // rgba(8,10,13,0.94) auf dem Blatt
            ("Streifen", Pruefzeichen.streifen, "#080a0d"),
            ("Vorbehalt", Pruefzeichen.vorbehaltSchrift, "#e6e8ec"),
        ]
        for (name, ton, hex) in blatt {
            XCTAssertEqual(ton.hex, hex, name)
        }
        XCTAssertEqual(Pruefzeichen.streifen, Farbton(rot: 8, gruen: 10, blau: 13))
        XCTAssertEqual(Pruefzeichen.streifenDeckung, 0.94)
    }

    /// Die Töne, die auch die Webseite führt, **gelesen aus `oberflaeche/seite.html`** —
    /// eine Bedeutung, eine Farbe, auf beiden Flächen (Blatt «Die Zeichen»).
    func testDieGemeinsamenToeneSindDieDerWebseite() throws {
        let seite = try String(contentsOf: wurzel().appendingPathComponent("oberflaeche/seite.html"),
                               encoding: .utf8)
        guard let anfang = seite.range(of: ":root {"),
              let ende = seite[anfang.upperBound...].range(of: "}") else {
            return XCTFail("seite.html hat keinen :root-Block mehr")
        }
        let block = String(seite[anfang.upperBound..<ende.lowerBound])
        func ton(_ name: String) -> String? {
            guard let r = block.range(of: "--\(name):") else { return nil }
            return String(block[r.upperBound...].drop(while: { $0 == " " }).prefix(7))
        }
        let paare: [(String, Farbton)] = [
            ("grund", Blattfarbe.grund), ("feld", Blattfarbe.feld), ("rand", Blattfarbe.linie),
            ("schrift", Blattfarbe.schrift), ("leise", Blattfarbe.leise),
            ("bestanden", Zeichenart.bestanden.rand),
            ("durchgefallen", Zeichenart.durchgefallen.rand),
            ("ungemessen", Zeichenart.nichtGemessen.rand), ("entwurf", Zeichenart.entwurf.rand),
        ]
        for (name, farbe) in paare {
            XCTAssertEqual(ton(name), farbe.hex, "--\(name)")
        }
    }

    /// Keine Urteilsfarbe ist eine Grundfarbe — **ein Rand am Bild sieht nie aus wie eine
    /// Beschriftung.** Befund der Durchsicht B: `.unbekannt` trug das Leise der Schrift.
    func testKeineUrteilsfarbeIstEineGrundfarbe() {
        for art in Zeichenart.allCases {
            XCTAssertFalse(Blattfarbe.grundfarben.contains(art.rand), "\(art): \(art.rand.hex)")
        }
        XCTAssertNotEqual(Zeichenart.unbekannt.rand, Blattfarbe.leise)
    }

    /// **Eine Abwesenheit, eng gefasst:** Ausserhalb des Kerns baut keine Datei der App einen
    /// `Farbton(hex:` — ein Ton im Format des Kerns, an ihm vorbei.
    ///
    /// **Mehr prüft diese Probe nicht** (Durchsicht der Verdrahtung, 22.09.2026): Sie sucht
    /// nur diese eine Schreibweise. Ein Ton als `#rrggbb`-Text, als Zahl durch 255 oder als
    /// Hex-Bytes sähe sie nicht. Die breitere Probe über alle Schreibweisen ist
    /// `FarbtonTests` (Einheit «Zeichnen»); diese hier bleibt bewusst so eng, damit die beiden
    /// nicht dasselbe zweimal behaupten.
    func testDieAppSchreibtKeineFarbtoeneAusserhalbDesKerns() throws {
        // DAS APP-PAKET UEBER DEN VERWEIS DES KERNS GEFUNDEN, nicht über seinen Namen: Der
        // Name steht nur in `Marke.swift` (`test_name_kennung_und_dienst_stehen_nur_in_der_marke`).
        // `Sources/` dieses Prüfpakets enthält genau einen Eintrag — den Verweis.
        let quellen = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources")
        let eintraege = try FileManager.default.contentsOfDirectory(
            at: quellen, includingPropertiesForKeys: nil)
        guard eintraege.count == 1, let verweis = eintraege.first else {
            return XCTFail("Sources/ hat nicht genau einen Eintrag: \(eintraege)")
        }
        let kern = verweis.resolvingSymlinksInPath()
        let app = kern.deletingLastPathComponent()
        guard let gang = FileManager.default.enumerator(at: app, includingPropertiesForKeys: nil) else {
            return XCTFail("App-Paket nicht gefunden: \(app.path)")
        }
        var gelesen = 0
        for case let datei as URL in gang where datei.pathExtension == "swift" {
            if datei.resolvingSymlinksInPath().path.hasPrefix(kern.path + "/") { continue }
            let text = try String(contentsOf: datei, encoding: .utf8)
            gelesen += 1
            XCTAssertFalse(text.contains("Farbton(hex:"),
                           "\(datei.lastPathComponent) baut einen Farbton(hex:) ausserhalb des Kerns")
        }
        XCTAssertGreaterThan(gelesen, 5, "die Probe muss Dateien gesehen haben")
    }

    private func wurzel() -> URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    }
}
