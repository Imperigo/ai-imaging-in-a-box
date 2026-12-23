/**
 * Visbox-eigen: **der Assistent im Browser, ohne Mac-App** (A1284, 22.12.2026).
 *
 * In der Mac-App führt die App das Gespräch (`Assistentengespraech`), und das bleibt so. Liegt die
 * Knotenansicht im Browser auf dem Visbox-Server (`/knoten/`) und ist kein Bote einer App da, führt
 * es dieses Modul: dieselben Regeln, derselbe Weg am Heim-PC (`POST /api/assistent`), dasselbe Feld
 * (`KosmoPanel.tsx` zeichnet nur, was `setzeGespraechVonApp` sagt).
 *
 *  - **Die Werkzeuge gehen immer mit.** Ohne `werkzeuge` läse der Server die Mappe vom Start, nicht
 *    die hier offene. Die Schritte, die der Heim-PC nennt (`schritte_offen`), führt diese Seite aus
 *    (`window.visboxKi.rufe`, Urheber «assistent», Kennung «A-n») und fragt mit ihrem Ergebnis weiter.
 *    `visbox_blick` und `visbox_maus` stehen nicht in `werkzeuge()` und gehen darum nicht mit.
 *  - **Ein Bild entsteht nie hier.** Was rendert, bleibt auch in «Voll» eine Karte: Die Lage der
 *    Vollautomatik holt nur die Mac-App, `rufe` bekommt `null`. Danach gilt «Freigeben» am Knoten.
 *  - **Die Regeln** (wie in der App): eine Frage zur Zeit; in den Verlauf nur, was der Server
 *    beantwortete; eine gescheiterte Frage liegt wieder im Feld (steht dort schon Neues, im Hinweis),
 *    der Satz des Servers im Hinweis, samt dem, was aus der Frage schon vorliegt; eine zu lange geht
 *    nicht hinaus. Wechselt die Mappe während einer Frage, läuft kein weiterer Schritt.
 *  - **Kein Kennwort in der Seite** (Entscheid 116 (6)): Der Aufruf geht an denselben Ursprung, die
 *    Anmeldung hängt der Browser an. Dieses Modul liest, speichert und sendet keine.
 *  - **Der Stand** kommt aus `GET /api/heim`, solange das Feld offen ist: beim Öffnen und danach alle
 *    `STAND_ALLE_MS`. Nur bei «bereit» steht das Eingabefeld, sonst der Satz des Heim-PC.
 */
import { modusAus } from '../../kosmo-orbit/src/state/kosmo-coop';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { abonniere, offeneVorschlaege, type KiAntwort } from '../../kosmo-orbit/src/modules/vis/ki-werkzeuge';
import {
  registriereGespraechWeg,
  setzeGespraechVonApp,
  useKosmoGespraech,
  type Assistentenstand,
  type Gespraechsbeitrag,
  type GespraechVonApp,
} from '../../kosmo-orbit/src/shell/kosmo-gespraech';
import { useKosmoStatus } from '../../kosmo-orbit/src/state/kosmo-status';
import { graphMappe } from './graph-sichern';
import { boteDerApp, MAPPE_GEWECHSELT, type VisboxKi } from './ki-wirt';
import { aufDemVisboxServer, imEigenenSchema, offeneMappeName } from './mappe';
import { boteDesWirts } from './wirt-bruecke';

/** So lang darf eine Nachricht sein: Abschrift von `NACHRICHT_HOECHSTENS` in `src/aiimaging/assistent.py`. */
export const NACHRICHT_HOECHSTENS = 2000;
/** So viele Beiträge gehen als Verlauf mit: Abschrift von `VERLAUF_HOECHSTENS`. */
export const VERLAUF_HOECHSTENS = 40;
/** So lang darf ein Beitrag im Verlauf sein: Abschrift von `VERLAUF_TEXT_HOECHSTENS`. */
export const VERLAUF_TEXT_HOECHSTENS = 4000;

export const WEG_ASSISTENT = '/api/assistent';
export const WEG_HEIM = '/api/heim';

/** Wie oft der Stand nachgesehen wird, solange das Feld offen ist. */
export const STAND_ALLE_MS = 8_000;
/** Wie lange eine Antwort auf den Stand dauern darf: Der Heim-PC braucht für `/api/heim` selbst bis etwa 9 s. */
export const FRIST_STAND_MS = 12_000;
/** Wie lange auf eine Antwort gewartet wird: wie die Mac-App (330 s, der Server begrenzt auf 240 s). */
export const FRIST_FRAGE_MS = 330_000;

/** «Was der Assistent nicht tut»: Abschrift von `Assistentengrenzen` im Kern der App. */
const GRENZEN = {
  titel: 'Was der Assistent nicht tut',
  satz: 'das Urteil am Bild ändern, eine Prüfung überspringen, etwas ohne «Anwenden» rechnen.',
};

export const SATZ_NACHGESEHEN = 'Der Assistent wird am Heim-PC nachgesehen …';
export const SATZ_HEIM_STUMM =
  'Der Heim-PC antwortet nicht. Prüfe, ob Visbox dort läuft; das Eingabefeld kommt dann von selbst.';
export const SATZ_KEINE_ANTWORT = 'Der Heim-PC antwortete nicht. Deine Frage steht wieder im Feld, schick sie noch einmal.';
export const SATZ_UNLESBAR = 'Die Antwort des Heim-PC liess sich nicht lesen. Deine Frage steht wieder im Feld.';
export const SATZ_OHNE_WERKZEUGE = 'Die Knotenansicht ist noch nicht bereit. Lade die Seite neu und frag dann noch einmal.';
export const SATZ_OHNE_TEXT = 'Der Assistent antwortete ohne Text. Frag bitte noch einmal, etwas genauer.';
export const SATZ_MAPPE_GEWECHSELT =
  'Die Mappe wurde gewechselt, während der Assistent antwortete. Es wurde kein weiterer Schritt ausgeführt. ' +
  'Deine Frage steht wieder im Feld, schick sie für die jetzige Mappe noch einmal.';
export const SATZ_KARTEN_VERWORFEN = 'Die Mappe wurde gewechselt. Die offenen Vorschläge gehörten zur vorigen Mappe und sind verworfen.';

/** Der Teil eines Satzes, der nicht stimmt, wenn im Feld inzwischen etwas anderes steht. */
const WIEDER_IM_FELD = /\s*Deine Frage steht wieder im Feld[^.]*\./;
export const satzWeitergetippt = (satz: string, frage: string): string =>
  `${satz.replace(WIEDER_IM_FELD, '')} Im Feld steht, was du inzwischen geschrieben hast. Deine Frage war: «${frage}»`;
export const satzKarteLiegt = (kennungen: readonly string[]): string =>
  kennungen.length === 1
    ? ` Aus dieser Frage liegt schon ein Vorschlag als Karte vor (${kennungen[0]}). Entscheide zuerst darüber, sonst kommt er beim erneuten Senden doppelt.`
    : ` Aus dieser Frage liegen schon Vorschläge als Karten vor (${kennungen.join(', ')}). Entscheide zuerst darüber, sonst kommen sie beim erneuten Senden doppelt.`;
export const SATZ_SCHON_GEAENDERT = ' Aus dieser Frage ist schon etwas geändert; beim erneuten Senden geschieht es noch einmal.';

/** Die Antwort nennt eine Karte, die nicht (mehr) offen ist: Das weiss nur die Seite, nicht der Heim-PC (A1551). */
export const satzKarteNichtOffen = (kennungen: readonly string[]): string =>
  kennungen.length === 1
    ? `Die Karte ${kennungen[0]} ist nicht mehr offen.`
    : `Die Karten ${kennungen.join(', ')} sind nicht mehr offen.`;
const kartenIn = (text: string): string[] =>
  /karte|vorschl/i.test(text) ? [...new Set([...text.replace(/[*_`]/g, '').matchAll(/\bA-\d+\b/g)].map((m) => m[0]))] : [];

/** Ein Zwischensatz steht im Hinweis als blosser Text: ohne die Zeichen für fett und Code. */
const ohneAuszeichnung = (text: string): string => text.replace(/\*\*|`/g, '');

// ------------------------------------------------------------------ was aus einer Antwort wurde (A1632)

/** `assistent.stand_der_antwort` am Heim-PC: die Zeile unter der Antwort, und woraus sie sich nachführen lässt. */
export interface Antwortstand {
  satz: string;
  /** Was unabhängig von den Karten feststeht («Angewendet: …»), sonst leer. */
  fest: string;
  /** Die Vorschläge dieser Antwort, über die der Architekt noch entscheidet. */
  karten: string[];
}
type Antwortbeitrag = Gespraechsbeitrag & { stand?: Antwortstand };

export const STAND_NICHTS = 'Nichts geändert';

type Entscheid = 'angewendet' | 'abgelehnt' | 'ging nicht' | 'verworfen';
/** Was aus den Karten dieser Seite wurde, je Kennung; was dort nicht steht, liegt noch offen. */
const entschieden = new Map<string, Entscheid>();
/** Was eine Karte vorschlug: Nach dem Entscheid ist sie weg. */
const kartenSatz = new Map<string, string>();

function liesStand(roh: unknown): Antwortstand | undefined {
  const o = objekt(roh);
  const satz = satzAus(o?.['satz']);
  if (!o || !satz) return undefined;
  const karten = Array.isArray(o['karten']) ? o['karten'].filter((k): k is string => typeof k === 'string') : [];
  return { satz, fest: satzAus(o['fest']) ?? '', karten };
}

const zahlwort = (n: number, einer: string, mehrere: string): string => (n === 1 ? einer : `${n} ${mehrere}`);

/**
 * Die Zeile unter einer Antwort. Solange alle ihre Karten liegen, ist es der Satz des Heim-PC. Danach
 * weiss nur diese Seite, was der Architekt entschied: Sie liest es am Werkzeugsatz ab, nie am Text.
 */
export function statuszeileVon(beitrag: Gespraechsbeitrag): string | null {
  const stand = (beitrag as Antwortbeitrag).stand;
  if (!stand) return null;
  const liegt = new Set(offeneVorschlaege().map((v) => v.kennung));
  const offen = stand.karten.filter((k) => liegt.has(k));
  if (offen.length === stand.karten.length) return stand.satz;
  const mit = (e: Entscheid): string[] => stand.karten.filter((k) => !liegt.has(k) && (entschieden.get(k) ?? 'verworfen') === e);
  const teile = stand.fest ? [stand.fest] : [];
  const angewendet = mit('angewendet');
  if (angewendet.length > 0) teile.push(`Angewendet: ${angewendet.map((k) => kartenSatz.get(k) ?? k).join(' · ')}`);
  if (offen.length > 0) teile.push(zahlwort(offen.length, 'Vorschlag liegt bereit', 'Vorschläge liegen bereit'));
  if (teile.length === 0) teile.push(STAND_NICHTS);
  const abgelehnt = mit('abgelehnt').length;
  const gingNicht = mit('ging nicht').length;
  const verworfen = mit('verworfen').length;
  if (abgelehnt > 0) teile.push(zahlwort(abgelehnt, 'Vorschlag abgelehnt', 'Vorschläge abgelehnt'));
  if (gingNicht > 0) teile.push(zahlwort(gingNicht, 'Vorschlag liess sich nicht anwenden', 'Vorschläge liessen sich nicht anwenden'));
  if (verworfen > 0) teile.push(zahlwort(verworfen, 'Vorschlag verworfen', 'Vorschläge verworfen'));
  return teile.join(' · ');
}

/** Wie Python die Länge zählt (`len(str)`): in Unicode-Zeichen, nicht in JavaScripts halben Zeichen. */
export function laenge(text: string): number {
  return [...text].length;
}

export function satzZuLang(zeichen: number): string {
  return `Die Nachricht ist länger als ${NACHRICHT_HOECHSTENS} Zeichen (jetzt ${zeichen}). Bitte kürzen, gesendet wurde nichts.`;
}

/** Der Verlauf, wie er hinausgeht: die letzten Beiträge, ein zu langer gekürzt mit «…» (nicht weggelassen). */
export function alsVerlauf(beitraege: readonly Gespraechsbeitrag[]): Gespraechsbeitrag[] {
  return beitraege.slice(-VERLAUF_HOECHSTENS).map((b) =>
    laenge(b.text) > VERLAUF_TEXT_HOECHSTENS
      ? { von: b.von, text: `${[...b.text].slice(0, VERLAUF_TEXT_HOECHSTENS - 1).join('')}…` }
      : { von: b.von, text: b.text },
  );
}

/** Was ein Schritt dem Modell zurückgibt: bei einer Karte derselbe Satz wie `Assistentenschrittergebnis`. */
export function schrittErgebnis(antwort: KiAntwort, kennung: string): string {
  return 'karte' in antwort
    ? `VORSCHLAG ${kennung} liegt als Karte beim Architekten: ${antwort.karte.zusammenfassung}. Er entscheidet; schlage dasselbe nicht noch einmal vor.`
    : antwort.sofort.text;
}

interface Schritt {
  werkzeug: string;
  argumente: Record<string, unknown>;
}

const objekt = (x: unknown): Record<string, unknown> | null =>
  x && typeof x === 'object' && !Array.isArray(x) ? (x as Record<string, unknown>) : null;
const satzAus = (x: unknown): string | null => (typeof x === 'string' && x.trim() !== '' ? x.trim() : null);

/** Ein Satz, der als Hinweis gezeigt wird, statt eines Fehlers der Maschine. */
class Absage extends Error {}

/** Eine Anfrage an den Heim-PC → ihr JSON-Objekt; jede Absage als Satz (`{"fehler": …}` des Servers). */
async function hole(holen: typeof fetch, weg: string, fristMs: number, rumpf?: unknown): Promise<Record<string, unknown>> {
  const abbruch = new AbortController();
  const uhr = setTimeout(() => abbruch.abort(), fristMs);
  try {
    let antwort: Response;
    let roh: string;
    try {
      antwort = await holen(weg, {
        signal: abbruch.signal,
        cache: 'no-store',
        ...(rumpf === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(rumpf) }),
      });
      roh = await antwort.text();
    } catch {
      throw new Absage(rumpf === undefined ? SATZ_HEIM_STUMM : SATZ_KEINE_ANTWORT);
    }
    let sicht: Record<string, unknown> | null = null;
    try {
      sicht = objekt(JSON.parse(roh));
    } catch {
      sicht = null;
    }
    if (!antwort.ok) throw new Absage(satzAus(sicht?.['fehler']) ?? (rumpf === undefined ? SATZ_HEIM_STUMM : SATZ_KEINE_ANTWORT));
    if (!sicht) throw new Absage(rumpf === undefined ? SATZ_HEIM_STUMM : SATZ_UNLESBAR);
    return sicht;
  } finally {
    clearTimeout(uhr);
  }
}

/** Die offenen Schritte einer Antwort; eine andere Form ist keine Antwort, die sich ausführen liesse. */
function liesSchritte(roh: unknown): Schritt[] {
  if (roh === undefined || roh === null) return [];
  if (!Array.isArray(roh)) throw new Absage(SATZ_UNLESBAR);
  return roh.map((s) => {
    const o = objekt(s);
    if (!o || typeof o['werkzeug'] !== 'string') throw new Absage(SATZ_UNLESBAR);
    return { werkzeug: o['werkzeug'], argumente: objekt(o['argumente']) ?? {} };
  });
}

/** Zu welcher Mappe Graph und Seite gerade gehören. */
interface Mappenstand {
  doc: unknown;
  graph: string | null;
  name: string | null;
}
const mappenstand = (): Mappenstand => ({ doc: useProject.getState().doc, graph: graphMappe(), name: offeneMappeName() });
/** Ohne Namen vorher ist es das erste Laden der Mappe beim Öffnen der Seite, kein Wechsel. */
const gleicheMappe = (a: Mappenstand, b: Mappenstand): boolean =>
  a.doc === b.doc && a.graph === b.graph && (a.name === null || a.name === b.name);

/** Zählt die Kennungen «A-1», «A-2», … über das Leben der Seite: Eine liegende Karte behält ihre. */
let schrittzahl = 0;

const STAENDE: readonly string[] = ['bereit', 'laedt', 'fehlt', 'aus'];

export interface BrowserAssistentWege {
  holen?: typeof fetch;
  /** Ob die Seite auf dem Visbox-Server liegt (Vorgabe: aus ihrer Adresse, nie im Schema der App). */
  aufDemServer?: boolean;
}

/**
 * Meldet das Gespräch im Browser an. **Mit einem Boten der App geschieht nichts**: Dann führt sie das
 * Gespräch. Gerufen nach `haengeWirtAn` (das den Weg ohne Boten abmeldet). Liefert das Abmelden.
 */
export function haengeBrowserAssistentAn(fenster: Window, wege: BrowserAssistentWege = {}): () => void {
  const aufDemServer = wege.aufDemServer ?? (aufDemVisboxServer() && !imEigenenSchema());
  if (!aufDemServer || boteDesWirts(fenster) || boteDerApp(fenster)) return () => undefined;
  const holen: typeof fetch = wege.holen ?? ((ziel, wie) => fetch(ziel, wie));
  const ki = (): VisboxKi | undefined => (fenster as unknown as { visboxKi?: VisboxKi }).visboxKi;

  let g: GespraechVonApp = {
    beitraege: [], wartet: false, hinweis: null, karte: null, stand: null, modell: null,
    feldSatz: SATZ_NACHGESEHEN, grenzen: GRENZEN, feld: null,
  };
  let verlauf: Gespraechsbeitrag[] = [];
  let mappe = mappenstand();
  /** Beiträge davor galten einer anderen Mappe: sichtbar bleiben sie, dem Modell gehen sie nicht mehr mit. */
  let verlaufAb = 0;
  /** Wie oft die Mappe wechselte: Eine Frage merkt sich die Zahl und vergleicht sie vor jedem Schritt. */
  let wechsel = 0;
  let abgemeldet = false;
  /** Was zuletzt im Eingabefeld getippt wurde: Bei gesperrtem Feld ist das Element weg, der Text im Feld nicht. */
  let getippt = '';
  const merkeTippen = (e: Event): void => {
    const ziel = e.target as HTMLTextAreaElement | null;
    if (ziel?.dataset?.['testid'] === 'kosmo-input') getippt = ziel.value;
  };
  fenster.document.addEventListener('input', merkeTippen, true);
  /** Steht im Feld etwas anderes als diese Frage? Dann nimmt `KosmoPanel` sie nicht zurück (`feldNachApp`). */
  const weitergetippt = (nachricht: string): boolean => {
    const jetzt = (fenster.document.querySelector<HTMLTextAreaElement>('[data-testid="kosmo-input"]')?.value ?? getippt).trim();
    return jetzt !== '' && jetzt !== nachricht;
  };

  const zeige = (neu: Partial<GespraechVonApp>): void => {
    if (abgemeldet) return;
    g = { ...g, ...neu };
    setzeGespraechVonApp(g);
  };
  const offenesFeld = (): boolean => useKosmoGespraech.getState().ansicht === 'gross';
  const insFeld = (text: string): GespraechVonApp['feld'] => ({ nummer: (g.feld?.nummer ?? 0) + 1, text });

  /**
   * Holt das Neue in den sichtbaren Teil des Verlaufs: die offene Karte samt ihren Knöpfen, sonst den
   * Hinweis, sonst den letzten Beitrag. Im kleinsten Fenster (1024x640) läge «Anwenden» sonst unter dem
   * Eingabefeld. Einen Takt später, wenn das Feld gezeichnet ist. Nach einem Fehler zuletzt der Hinweis,
   * auch neben einer Karte: Er sagt, was mit der Frage ist.
   */
  const insBild = (fehler = false): void => {
    setTimeout(() => {
      if (abgemeldet) return;
      const alle = (testid: string) => [...fenster.document.querySelectorAll(`[data-testid="${testid}"]`)];
      const karte = alle('assistent-ki-karte')[0];
      const ziele = karte
        ? [karte, karte.querySelector('[data-testid="assistent-ki-anwenden"]'), fehler ? alle('assistent-hinweis').at(-1) : null]
        : [alle('assistent-beitrag').at(-1), g.wartet ? null : alle('assistent-stand').at(-1), g.hinweis ? alle('assistent-hinweis').at(-1) : null];
      for (const ziel of ziele) ziel?.scrollIntoView?.({ block: 'nearest' });
    }, 0);
  };

  const pruefeMappe = (): void => {
    const jetzt = mappenstand();
    const gleich = gleicheMappe(mappe, jetzt);
    mappe = jetzt;
    if (gleich) return;
    wechsel += 1;
    verlaufAb = verlauf.length;
    // EINE KARTE GEHÖRT ZUR MAPPE, IN DER SIE ENTSTAND (Mac-Befund 0.3.33): Eine kopierte Mappe trägt
    // dieselben Kennungen, «Anwenden» träfe sonst den falschen Graph.
    const verworfen = ki()?.verwirf(MAPPE_GEWECHSELT) ?? [];
    if (verworfen.length > 0) zeige({ hinweis: SATZ_KARTEN_VERWORFEN });
  };

  const frage = async (roh: string): Promise<void> => {
    const nachricht = roh.trim();
    if (nachricht === '' || g.wartet) return;
    const zeichen = laenge(nachricht);
    if (zeichen > NACHRICHT_HOECHSTENS) return zeige({ hinweis: satzZuLang(zeichen) });
    const werkzeuge = (ki()?.werkzeuge() ?? []).map((w) => ({ name: w.name, description: w.description, inputSchema: w.inputSchema }));
    if (werkzeuge.length === 0) return zeige({ hinweis: SATZ_OHNE_WERKZEUGE });
    pruefeMappe();
    const beimFragen = wechsel;
    const pruefeWechsel = (): void => {
      pruefeMappe();
      if (wechsel !== beimFragen) throw new Absage(SATZ_MAPPE_GEWECHSELT);
    };
    const bitte = { nachricht, verlauf: alsVerlauf(verlauf.slice(verlaufAb)), werkzeuge };
    const schritte: (Schritt & { ergebnis: string })[] = [];
    const kennungen: string[] = [];
    getippt = '';
    zeige({ beitraege: [...verlauf, { von: 'mensch', text: nachricht }], wartet: true, hinweis: null, feld: insFeld('') });
    insBild();
    try {
      for (;;) {
        // Wie viele Schritte eine Frage machen darf, sagt der Heim-PC (`SCHRITTE_HOECHSTENS`).
        const sicht = await hole(holen, WEG_ASSISTENT, FRIST_FRAGE_MS, { ...bitte, ...(schritte.length > 0 ? { schritte } : {}) });
        if (abgemeldet) return;
        pruefeWechsel();
        const text = satzAus(sicht['antwort']);
        const offen = liesSchritte(sicht['schritte_offen']);
        if (offen.length === 0) {
          const stand = liesStand(sicht['stand']);
          const antwort: Antwortbeitrag = { von: 'assistent', text: text ?? SATZ_OHNE_TEXT, ...(stand ? { stand } : {}) };
          verlauf = [...verlauf, { von: 'mensch', text: nachricht }, antwort];
          // DER ZWISCHENSATZ GEHT, WENN NICHTS AUS IHM WURDE (A1551): «Aus deiner Frage übernommen …» neben
          // einer Antwort ohne Karte läse sich wie getan.
          const offene = (ki()?.offene() ?? []).map((k) => k.kennung);
          const wurdeEtwas = kennungen.some((k) => offene.includes(k)) || schritte.some((s) => s.ergebnis.startsWith('ANGEWENDET'));
          const weg = kartenIn(text ?? '').filter((k) => !offene.includes(k));
          const hinweis = [wurdeEtwas ? g.hinweis : null, weg.length > 0 ? satzKarteNichtOffen(weg) : null].filter(Boolean).join(' ');
          zeige({ beitraege: verlauf, wartet: false, hinweis: hinweis || null });
          // BEI GESCHLOSSENEM FELD steht die Antwort als Blase an der Kugel: auch dort mit ihrem Stand.
          const { antwortBlase, setzeAntwortBlase } = useKosmoStatus.getState();
          const zeile = statuszeileVon(antwort);
          if (antwortBlase && zeile && !offenesFeld()) setzeAntwortBlase({ ...antwortBlase, text: `${antwortBlase.text} · ${zeile}` });
          return insBild();
        }
        zeige({ hinweis: text && ohneAuszeichnung(text) });
        for (const s of offen) {
          pruefeWechsel();
          schrittzahl += 1;
          const kennung = `A-${schrittzahl}`;
          kennungen.push(kennung);
          let ergebnis: string;
          try {
            ergebnis = schrittErgebnis(ki()!.rufe({ kennung, ...s, urheber: 'assistent' }, modusAus(), null), kennung);
          } catch (fehler) {
            ergebnis = `FEHLER: ${fehler instanceof Error ? fehler.message : String(fehler)}`;
          }
          schritte.push({ ...s, ergebnis });
        }
      }
    } catch (fehler) {
      let satz = fehler instanceof Absage ? fehler.message : SATZ_UNLESBAR;
      if (weitergetippt(nachricht)) satz = satzWeitergetippt(satz, nachricht);
      // Nach einem Wechsel der Mappe sind die Karten verworfen, und Getanes gehört zur vorigen Mappe.
      if (wechsel === beimFragen) {
        const liegen = (ki()?.offene() ?? []).map((k) => k.kennung).filter((k) => kennungen.includes(k));
        if (liegen.length > 0) satz += satzKarteLiegt(liegen);
        if (schritte.some((s) => s.ergebnis.startsWith('ANGEWENDET'))) satz += SATZ_SCHON_GEAENDERT;
      }
      zeige({ beitraege: verlauf, wartet: false, hinweis: satz, feld: insFeld(roh) });
      insBild(true);
      // Woran es liegt, sagt oft der Stand (Ollama ist inzwischen aus): gleich nachsehen.
      void siehNach();
    }
  };

  // ------------------------------------------------------------------------------------ der Stand
  let uhr: ReturnType<typeof setTimeout> | null = null;
  let siehtNach = false;
  const offen = (): boolean => !abgemeldet && offenesFeld();
  const siehNach = async (): Promise<void> => {
    if (siehtNach || !offen()) return;
    siehtNach = true;
    if (uhr) clearTimeout(uhr);
    uhr = null;
    try {
      const a = objekt((await hole(holen, WEG_HEIM, FRIST_STAND_MS))['assistent']);
      const stand = STAENDE.includes(a?.['stand'] as string) ? (a!['stand'] as Assistentenstand) : null;
      zeige({ stand, modell: satzAus(a?.['modell']), feldSatz: stand === 'bereit' ? null : (satzAus(a?.['satz']) ?? SATZ_HEIM_STUMM) });
    } catch (fehler) {
      zeige({ stand: null, feldSatz: fehler instanceof Absage ? fehler.message : SATZ_HEIM_STUMM });
    } finally {
      siehtNach = false;
      if (offen()) uhr = setTimeout(() => void siehNach(), STAND_ALLE_MS);
    }
  };

  zeige({});
  registriereGespraechWeg((w) => {
    // «Anwenden», «Ablehnen», «Ändern» gibt es nur an der Vorschlagskarte ohne Werkzeuge; die Karten
    // der Werkzeuge entscheidet das Feld selbst am Werkzeugsatz.
    if (w.tat === 'frage') void frage(w.text);
  });
  const abFeld = useKosmoGespraech.subscribe((z, vorher) => {
    if (z.ansicht !== vorher.ansicht && z.ansicht === 'gross') void siehNach();
  });
  const abMappe = useProject.subscribe(() => pruefeMappe());
  // «ANWENDEN», DAS NICHT GING, BLEIBT NICHT STILL (der Graph passt nicht mehr): in der App sagt es ihre Leiste.
  const abKarten = abonniere((e) => {
    if (e.art === 'karte') kartenSatz.set(e.vorschlag.kennung, e.vorschlag.zusammenfassung);
    if (e.art === 'entschieden') {
      const wie = e.angewendet ? (e.ergebnis.ok ? 'angewendet' : 'ging nicht') : e.ergebnis.text.startsWith('ABGELEHNT') ? 'abgelehnt' : 'verworfen';
      entschieden.set(e.kennung, wie);
    }
    if (e.art === 'entschieden' && e.angewendet && !e.ergebnis.ok && e.kennung.startsWith('A-')) zeige({ hinweis: e.ergebnis.text });
  });
  void siehNach();

  return () => {
    abgemeldet = true;
    if (uhr) clearTimeout(uhr);
    abFeld();
    abMappe();
    abKarten();
    fenster.document.removeEventListener('input', merkeTippen, true);
    registriereGespraechWeg(null);
  };
}
