/**
 * MODELL LADEN — die Lade-Fähigkeit des Modell-Knotens, die der WIRT bereitstellt.
 *
 * Anlass (Owner-Entscheid 90 der Visbox, 14.10.2026, Blatt 21): Der Modell-Knoten
 * bekommt «Datei laden …». Das Vis-Werkzeug läuft aber in zwei Programmen:
 *
 * - **In KosmoOrbit** kommt das Gebäude aus dem Entwurf — es wird dort gebaut, und
 *   `exportGlb` macht daraus das glb. Eine Datei zu laden gehört hier nicht zum
 *   Modell-Knoten. **Niemand registriert etwas, und der Knoten zeigt wie bisher nur
 *   «Szene: N Bauteile (GLB)».**
 * - **In Visbox** kommt das Gebäude aus einer Mappe am Heim-PC. Visbox registriert hier
 *   einen Wirt, der eine Datei an seinen Server schickt (dort wird umgewandelt und die
 *   Mappe angelegt); der Knoten zeigt dann Knopf, Formate, Fortschritt und Ergebnis.
 *
 * Darum steht hier **kein** Weg zu einem Server und kein Format: Beides weiss nur der Wirt.
 * Derselbe Knoten-Code läuft in beiden Programmen; was sich unterscheidet, ist allein, ob
 * jemand `registriereModellLaden` gerufen hat.
 *
 * Ohne React-Abhängigkeit im Kern: ein kleiner Speicher mit Hörern, den der Knoten über
 * `useSyncExternalStore` liest (`ModellKnoten.tsx`).
 */

import { mitZahl } from './einzahl';

/** Was der Modell-Knoten gerade zeigt — die vier Zustände von Blatt 21. */
export type ModellLadeZustand =
  /** (1) Noch kein Modell — Knopf «Datei laden …» und darunter die Formate. */
  | { stand: 'leer'; satz?: string }
  /** (2) Wird umgewandelt. `anteil` 0…1 nur, wenn der Wirt echten Fortschritt kennt. */
  | { stand: 'laeuft'; datei: string; satz: string; anteil?: number }
  /** (3) Geladen: «Szene: N Bauteile (aus IFC)», die Mappe, Knopf «Andere Datei …». */
  | {
      stand: 'geladen';
      /** `null`: die Mappe weiss die Zahl nicht (A0261) — der Knoten sagt «unbekannt», nie 0. */
      bauteile: number | null;
      /** Woraus das Modell kam, für einen Menschen («IFC», «glb», «OBJ» …). */
      herkunft: string;
      /** Name der Mappe, in der das Modell jetzt liegt. */
      mappe: string;
      /** Die wievielte Fassung des Modells in dieser Mappe (1 beim ersten Laden). */
      fassung?: number;
      satz?: string;
      /** A1423 (Visbox): Das Laden hat eine andere Mappe geöffnet, diese war es vorher. */
      vorher?: string;
      /** A1481 (Visbox): Das ersetzte Modell und die Angabe zur Hochachse passen nicht zusammen. */
      oben?: HochachseFrage;
    }
  /** (4) Nicht lesbar — mit dem Satz, warum, und was stattdessen zu tun ist. `noch`: das
   *  Modell, das davor geladen war und weiter gilt (KV-STARTGRAPH, Visbox-Plan «Modell laden
   *  im Knoten»): eine unlesbare zweite Datei nimmt das erste Modell nicht weg, und der
   *  Knoten soll das sagen, statt nur den Fehler zu zeigen. */
  | {
      stand: 'fehler';
      satz: string;
      datei?: string;
      noch?: GeladenesModell;
      /** A1339 (Visbox): Der Name ist gleich, der Inhalt anders. Nichts ist geändert, der Knoten
       *  stellt die Frage mit drei Knöpfen. */
      frage?: ModellFrage;
      /** A1584 (Visbox): Die neue Mappe ist angelegt, hier aber nicht gelesen. Der Knoten bietet
       *  «Nochmals versuchen», das ruft dies. */
      nochmals?: () => void;
    };

/** Die Rückfrage des Wirts vor dem Ersetzen (A1339). `kennung` geht mit der Antwort zurück. */
export interface ModellFrage {
  kennung: string;
  datei: string;
  mappe: string;
  /** Die Nummer, die das Modell als neue Fassung bekäme. */
  fassung: number;
  /** So hiesse die neue Mappe. */
  neueMappe: string;
  /** A1423: `mappe` ist die offene, und sie heisst anders als die Datei. Vorgabe ist die neue Mappe. */
  andereMappe?: boolean;
  /** A1423: eine weitere Mappe, die schon eine Datei dieses Namens trägt. */
  vorhanden?: { mappe: string; fassung: number };
}

/** A1481: Satz und Knöpfe zur Hochachse, wörtlich vom Wirt (dieselben wie auf seiner Web-Seite). */
export interface HochachseFrage {
  /** Womit gerechnet wird; `null`: Es ist noch nichts gewählt. */
  achse: string | null;
  satz: string;
  knoepfe: { achse: string; text: string }[];
  /** Der Wirt will eine Antwort: Die neue Datei hat die Angabe abgelöst, oder die Messung widerspricht ihr. */
  frage?: boolean;
  /** Was der Wirt gespeichert hatte, als er fragte; geht mit der Wahl zurück. */
  angabe: string | null;
}

export type ModellAntwort = 'neue_fassung' | 'neue_mappe' | 'vorhandene' | 'nichts';

/** Was von einem geladenen Modell genannt wird, wenn danach eine Datei nicht lesbar war. */
export interface GeladenesModell {
  bauteile: number | null;
  herkunft: string;
  mappe: string;
  fassung?: number;
  /** Die Frage zur Hochachse gilt weiter (A1481). */
  oben?: HochachseFrage;
}

/** Was der Wirt bereitstellt. */
export interface ModellLadeWirt {
  /** Die Formate zum Anzeigen unter dem Knopf, in der Reihenfolge des Wirts. */
  formate: readonly string[];
  /** Für `<input type="file" accept>` — Endungen mit Punkt, durch Komma getrennt. */
  annehmen: string;
  /**
   * Lädt die Datei. `melde` darf beliebig oft einen Zwischenstand liefern (in der Regel
   * `laeuft`); das Ergebnis ist der Endzustand (`geladen` oder `fehler`). Wirft der Wirt,
   * zeigt der Knoten den Fehlertext als Zustand `fehler`.
   */
  laden(datei: File, melde: (zustand: ModellLadeZustand) => void): Promise<ModellLadeZustand>;
  /** Beantwortet die Rückfrage (A1339). `null`: Es bleibt, wie es war. */
  antworten?(
    frage: ModellFrage,
    antwort: ModellAntwort,
    melde: (zustand: ModellLadeZustand) => void,
  ): Promise<ModellLadeZustand | null>;
  /** Speichert die gewählte Hochachse (A1481) und gibt den neuen Zustand. Wirft mit einem Satz. */
  achseWaehlen?(frage: HochachseFrage, achse: string): Promise<ModellLadeZustand>;
}

/** A1617: `zuerst` galt vor dem ersten Wechsel, also für Bilder, die ihre Achse noch nicht nennen. */
export interface Hochachse {
  jetzt: 'Y' | 'Z';
  zuerst: 'Y' | 'Z';
}

interface Stand {
  wirt: ModellLadeWirt | null;
  zustand: ModellLadeZustand;
  /** A1617: Welche Hochachse der Wirt für das gezeigte Modell nimmt. Fehlt in KosmoOrbit. */
  hochachse?: Hochachse;
}

let stand: Stand = { wirt: null, zustand: { stand: 'leer' } };
const hoerer = new Set<() => void>();

function setze(neu: Partial<Stand>): void {
  stand = { ...stand, ...neu };
  for (const h of hoerer) h();
}

/**
 * Der Wirt stellt die Lade-Fähigkeit bereit — oder nimmt sie mit `null` zurück. Darf
 * mehrfach gerufen werden (etwa wenn die Formate erst nach einer Anfrage feststehen).
 */
export function registriereModellLaden(wirt: ModellLadeWirt | null): void {
  setze({ wirt, ...(wirt ? {} : { zustand: { stand: 'leer' } as ModellLadeZustand }) });
}

/** Der registrierte Wirt, oder `null` (KosmoOrbit: es gibt keinen). */
export function modellLadenWirt(): ModellLadeWirt | null {
  return stand.wirt;
}

/** Der Wirt setzt den Zustand von aussen — etwa, wenn beim Start schon ein Modell da ist. */
export function setzeModellLadeZustand(zustand: ModellLadeZustand): void {
  setze({ zustand });
}

export function modellLadeStand(): Stand {
  return stand;
}

/** A1617: Der Wirt sagt es zusammen mit den Bytes des Modells (`setzeModellGlb`): Beides gilt gleich lang. */
export function setzeHochachse(hochachse: Hochachse): void {
  setze({ hochachse });
}

export function rechenHochachse(): Hochachse | undefined {
  return stand.hochachse;
}

/** Ob der Wirt das gezeigte Modell mit Z oben rechnet; dann dreht die Vorschau es ebenso. */
export function rechnetMitZOben(): boolean {
  return stand.hochachse?.jetzt === 'Z';
}

export function abonniereModellLaden(h: () => void): () => void {
  hoerer.add(h);
  return () => {
    hoerer.delete(h);
  };
}

/**
 * Eine Datei laden: Zustand `laeuft`, dann der Endzustand des Wirts. Läuft schon eine
 * Datei, wird die zweite **nicht** angenommen — zwei Umwandlungen, die beide in dieselbe
 * Mappe schreiben wollen, gäben zwei Stände, und der zweite überschriebe den ersten.
 *
 * @returns der Endzustand, oder `null`, wenn nichts geschah (kein Wirt, schon am Laden).
 */
export async function ladeModellDatei(datei: File): Promise<ModellLadeZustand | null> {
  const wirt = stand.wirt;
  if (!wirt || stand.zustand.stand === 'laeuft') return null;
  return fuehreAus(datei, () => wirt.laden(datei, (zwischen) => setze({ zustand: zwischen })));
}

/**
 * Die Antwort auf die Rückfrage im Modell-Knoten (A1339). Sie gilt der Frage, die gerade dasteht:
 * Ohne Frage geschieht nichts, und während sie unterwegs ist, wird keine zweite angenommen.
 */
export async function beantworteModellFrage(antwort: ModellAntwort): Promise<ModellLadeZustand | null> {
  const { wirt, zustand } = stand;
  if (!wirt?.antworten || zustand.stand !== 'fehler' || !zustand.frage) return null;
  const { frage, noch } = zustand;
  const antworten = wirt.antworten.bind(wirt);
  return fuehreAus({ name: frage.datei }, async () =>
    (await antworten(frage, antwort, (zwischen) => setze({ zustand: zwischen })))
      ?? (noch ? { stand: 'geladen', ...noch } : { stand: 'leer' }));
}

/** Die Wahl der Hochachse im Modell-Knoten (A1481). Gibt den Satz zurück, wenn sie nicht gespeichert ist. */
export async function waehleHochachse(achse: string): Promise<string | null> {
  const { wirt, zustand } = stand;
  const oben = geltendesModell(zustand)?.oben;
  if (!wirt?.achseWaehlen || !oben) return null;
  try {
    const neu = await wirt.achseWaehlen(oben, achse);
    // Inzwischen kann eine andere Datei laden oder geladen sein: Dann gilt deren Zustand.
    if (stand.zustand === zustand) setze({ zustand: neu });
    return null;
  } catch (fehler) {
    return fehler instanceof Error ? fehler.message : String(fehler);
  }
}

async function fuehreAus(datei: { name: string }, tu: () => Promise<ModellLadeZustand>): Promise<ModellLadeZustand> {
  // Was jetzt gilt — bleibt es nach einem Fehler, nennt der Knoten es weiter.
  const vorher = geltendesModell(stand.zustand);
  setze({ zustand: { stand: 'laeuft', datei: datei.name, satz: `«${datei.name}» wird geladen …` } });
  let ende: ModellLadeZustand;
  try {
    ende = await tu();
  } catch (fehler) {
    ende = {
      stand: 'fehler',
      datei: datei.name,
      satz: fehler instanceof Error ? fehler.message : String(fehler),
    };
  }
  if (ende.stand === 'fehler' && vorher && !ende.noch) ende = { ...ende, noch: vorher };
  setze({ zustand: ende });
  return ende;
}

/** Das Modell, das in diesem Zustand gilt: das geladene, oder nach einem Fehler das davor. */
export function geltendesModell(z: ModellLadeZustand): GeladenesModell | undefined {
  if (z.stand === 'geladen') {
    return { bauteile: z.bauteile, herkunft: z.herkunft, mappe: z.mappe, ...(z.fassung ? { fassung: z.fassung } : {}), ...(z.oben ? { oben: z.oben } : {}) };
  }
  if (z.stand === 'fehler') return z.noch;
  return undefined;
}

/** Die Zeile «Szene: N Bauteile (aus IFC)» eines geladenen Modells — eine Stelle für
 *  Knoten und Proben. (Ohne Wirt bleibt die bisherige Zeile «Szene: N Bauteile (GLB)», s. `szeneZeileGlb`.) */
export function szeneZeile(bauteile: number | null, herkunft: string): string {
  // A0261: Weiss die Mappe die Zahl nicht, steht «unbekannt» — nie «0 Bauteile».
  if (bauteile === null) return `Szene: Bauteile unbekannt (aus ${herkunft})`;
  return `Szene: ${mitZahl(bauteile, 'Bauteil', 'Bauteile')} (aus ${herkunft})`;
}

/** Die Zeile ohne Wirt, «Szene: N Bauteile (GLB)» — bei einem Bauteil «Szene: 1 Bauteil (GLB)». */
export function szeneZeileGlb(bauteile: number): string {
  return `Szene: ${mitZahl(bauteile, 'Bauteil', 'Bauteile')} (GLB)`;
}
