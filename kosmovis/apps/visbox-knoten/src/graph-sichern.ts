/**
 * Der Graph der Knotenansicht übersteht das Neuladen (Visbox-eigen, 15.10.2026).
 *
 * Anlass (HomeStation, auf-20261015-286): In Visbox lebt das Dokument nur in dieser Seite — kein
 * Tresor, keine Mitarbeitenden. Nach dem Neuladen war der Graph weg. Der Wirt sichert darum die
 * Render-Graphen (Einträge der Art `visgraph`) je Mappe auf dem Heim-PC (`./graph`, siehe
 * `oberflaeche/server.py` WEG_KNOTEN_GRAPH und `aiimaging.knotenweg.schreibe_graph`) und legt sie
 * beim Öffnen wieder ins Dokument — VOR dem ersten Bild, damit der fertige Anfang (Entscheid 91)
 * nicht zusätzlich angelegt wird.
 *
 * Beim Legen wird ein Graph **einmal sanft entzerrt, nur wenn Knoten sich überlappen**
 * (Owner-Befund am Mac, 20.10.2026: die Auto-Kamera lag über dem unteren Rand des Modell-Knotens,
 * seit der mit dem 3D-Fenster gewachsen ist — der Graph war vorher gesichert). Ohne Überlappung
 * bleibt jede Lage, wie sie gesichert ist (`entzerreGraph` in `knoten-entzerren.ts`). Der Wirt
 * hat die Lade-Fähigkeit zu diesem Zeitpunkt schon gemeldet (`main.tsx`), die Höhe des
 * Modell-Knotens stimmt also.
 *
 * Seit den Kopfteilen (Entscheide 115/116, 20.10.2026) meldet das Sichern seine Lage an den
 * Speichern-Kreis (wortgleich aus KosmoOrbit): «sichert …», «Gesichert · zuletzt HH:MM» oder
 * «NICHT gesichert» mit Grund — auch dann, wenn der Heim-PC mit einem Fehler antwortet, statt dass
 * die Anzeige still «gesichert» sagt (Fund F7 dort).
 */
import type { VisGraph } from '@kosmo/kernel';
import { melde } from '@kosmo/ui';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import type { AutosaveLage } from '../../kosmo-orbit/src/state/project-vault';
import { entzerreGraph } from '../../kosmo-orbit/src/modules/vis/knoten-entzerren';
import { legeAnfangBeimOeffnen, startGraphAnlegen } from '../../kosmo-orbit/src/modules/vis/start-graph';
import { useVisRuntime } from '../../kosmo-orbit/src/modules/vis/vis-runtime';
import { satzFuerMenschen } from './mappe';

/** Wie lange nach der letzten Änderung gesichert wird. */
export const SICHERN_NACH_MS = 1000;

/** Die Render-Graphen des Dokuments. */
export function renderGraphen(): VisGraph[] {
  return useProject.getState().doc.byKind<VisGraph>('visgraph');
}

/** Legt gesicherte Graphen ins Dokument (ohne Rückgängig-Schritt: Es ist der Stand beim Öffnen). */
export function legeGraphen(graphen: VisGraph[]): number {
  if (graphen.length === 0) return 0;
  const { doc } = useProject.getState();
  doc.apply(graphen.filter((g) => !doc.get(g.id)).map((g) => ({ id: g.id, before: null, after: entzerreGraph(g) })));
  useProject.setState((s) => ({ revision: s.revision + 1 }));
  return graphen.length;
}

/**
 * Mac-Befund 0.3.33 (22.10.2026, Protokoll 74 §231): **die Mappe, deren Graph diese Seite gelesen
 * hat.** Der Heim-PC hat EINE «zuletzt geöffnete» Mappe für alle Geräte. Öffnete ein anderes Gerät
 * eine andere Mappe, sicherte eine schon offene Knotenansicht ihren Graph bis 0.3.34 in DIESE — der
 * Heim-PC nahm beim Sichern die Mappe, die gerade zuletzt offen war. Jetzt nennt der Heim-PC beim
 * Lesen die Kennung (`mappe`), und gesichert wird mit `?mappe=` genau dorthin. `null`: keine
 * genannt (Mappe am Mac — die App sichert dann in die offene Mappe am Mac, wie bisher).
 */
let mappeDesGraphen: string | null = null;

/** Die Kennung der Mappe, deren Graph die Seite gelesen hat (`null`: keine genannt). */
export function graphMappe(): string | null {
  return mappeDesGraphen;
}

/**
 * §231 Nachtrag (22.10.2026): **der Stand, auf dem diese Seite arbeitet.** Der Mac und ein zweites
 * Gerät arbeiteten gleichzeitig in derselben Mappe; eine offene Knotenansicht zieht fremde
 * Änderungen nicht nach, und ihr nächstes Sichern hätte sie still überschrieben. Der Heim-PC nennt
 * beim Lesen den Stand (`stand`), die Seite sichert mit `&stand=`; hat inzwischen ein anderes Gerät
 * gesichert, weist der Heim-PC ab (409, «… neu laden»), und der Speichern-Kreis sagt es.
 * `null`: keiner genannt (Mappe am Mac, ältere Heim-PC) — dann wie bisher.
 */
let standDesGraphen: string | null = null;

/** A1578: Die Ansicht hat den Graph einer Mappe gelesen (einen `platz` gibt es nur für eine Mappe). */
export function graphHatMappe(): boolean {
  return platzDesGraphen !== null && mappeDesGraphen !== null;
}

/**
 * A1584: Gehört die Mappe mit diesem Kennzeichen zum Graph, der hier steht? Am Platz erkannt, nicht am
 * Namen: Zwei Mappen an verschiedenen Orten können gleich heissen. Ohne gelesenen Graph `true`. Wirft,
 * wenn der Heim-PC nicht antwortet.
 */
export async function gehoertZumGraph(ort: string, signal?: AbortSignal): Promise<boolean> {
  if (platzDesGraphen === null) return true;
  if (geprueft?.ort !== ort) {
    const antwort = await fetch(`./graph?ort=${encodeURIComponent(ort)}`, signal ? { signal } : {});
    if (!antwort.ok) return false;
    geprueft = { ort, platz: text(((await antwort.json()) as { platz?: unknown } | null)?.platz) };
  }
  return geprueft.platz === platzDesGraphen;
}
/** Der Platz zum zuletzt geprüften Kennzeichen; er ändert sich nicht. */
let geprueft: { ort: string; platz: string | null } | null = null;

export function graphStand(): string | null {
  return standDesGraphen;
}

/**
 * A0835 (Audit 24.11.2026, V3): **die Anfragenummer der gelesenen Mappe.** Sie zählt bei jedem
 * Lesen einer Mappe hoch. Ein Sicher-Aufruf merkt sich die Nummer, mit der er startete; kommt seine
 * Antwort erst nach dem Wechsel zu einer anderen Mappe, ändert sie weder den Speichern-Kreis noch
 * den Stand der jetzigen.
 */
let anfrageNummer = 0;

/** Nur für Proben. */
export function setzeGraphMappe(kennung: string | null, stand: string | null = null): void {
  anfrageNummer += 1;
  platzDesGraphen = null;
  mappeDesGraphen = kennung;
  standDesGraphen = stand;
}

function text(x: unknown): string | null {
  return typeof x === 'string' && x.trim() !== '' ? x : null;
}

/**
 * A1511: **der Platz der gelesenen Mappe** (ein Kennzeichen des Heim-PC, kein Pfad). Gesichert wird mit
 * `&platz=`, damit auch eine Mappe in einem anderen Ordner und die richtige von zwei gleichnamigen
 * gefunden wird, nachdem am Heim-PC schon eine andere offen ist. `null`: keiner genannt.
 */
let platzDesGraphen: string | null = null;

function merkeMappe(sicht: { mappe?: unknown; stand?: unknown; platz?: unknown }): void {
  platzDesGraphen = text(sicht.platz);
  mappeDesGraphen = text(sicht.mappe);
  standDesGraphen = text(sicht.stand);
}

/**
 * Entscheid 129 (22.10.2026): Die Mac-App öffnet die Knotenansicht mit `?mappe=<Name>` — der Mappe,
 * die SIE zuletzt offen hatte, nicht der, die ein anderes Gerät zuletzt geöffnet hat. Gelesen wird
 * dann diese (wie `./mappe`, `./modell.glb`, Skizzen und Standpunkte schon mit `location.search`).
 * Nach «Datei laden …» fällt die Angabe aus der Adresse (`verfolge`), dann gilt die neue Mappe.
 */
export function mappeAusAdresse(suche: string = typeof location !== 'undefined' ? location.search : ''): string | null {
  return text(new URLSearchParams(suche).get('mappe'));
}

/**
 * A0830 (externes Audit 24.11.2026, Befund V1): Die Visbox-Seite öffnet die Knotenansicht mit
 * `?ordner=<Mappe>`. `ladeMappe` und `modell.glb` reichten das durch, der Graph kam bis 0.3.77 aber aus
 * `./graph` ohne Angabe, also aus der Mappe, die ein anderes Fenster oder Gerät zuletzt geöffnet hatte:
 * Modell A, Graph B, und gesichert wurde mit der Kennung von B. Jetzt fragt der Graph mit derselben
 * Mappenangabe. Gesichert wird weiter nur mit `?mappe=<Kennung>`, nie mit einem Pfad (`server.py`).
 */
export function ordnerAusAdresse(suche: string = typeof location !== 'undefined' ? location.search : ''): string | null {
  return text(new URLSearchParams(suche).get('ordner'));
}

/** Die Kennung einer Mappe ist ihr Ordnername (`mappenpaket.finde`, `server.py` beim Lesen des Graphen). */
function kennungAusOrdner(ordner: string | null): string | null {
  if (!ordner) return null;
  return text(ordner.split(/[/\\]/).filter((teil) => teil !== '').pop());
}

/**
 * Der Weg zum Lesen: mit der Mappe aus der Adresse (Entscheid 129: `?mappe=`, sonst A0830: `?ordner=`
 * wie `./mappe` und `./modell.glb`), ohne Angabe die zuletzt geöffnete (Entscheid 85 B). Nennt die
 * Adresse beides, gilt die Kennung, wie am Heim-PC (`_knoten_ordner`).
 */
export function leseWeg(suche?: string): string {
  // A1511: blieb die Ansicht bei ihrer Mappe, nennt die Adresse deren `?ort=`.
  const ort = text(new URLSearchParams(suche ?? (typeof location !== 'undefined' ? location.search : '')).get('ort'));
  if (ort) return `./graph?ort=${encodeURIComponent(ort)}`;
  const mappe = mappeAusAdresse(suche);
  if (mappe) return `./graph?mappe=${encodeURIComponent(mappe)}`;
  const ordner = ordnerAusAdresse(suche);
  return ordner ? `./graph?ordner=${encodeURIComponent(ordner)}` : './graph';
}

/** Der Weg zum Sichern: mit der gelesenen Mappe und ihrem Stand, sonst wie bisher. */
export function sicherWeg(): string {
  const frage = new URLSearchParams();
  if (mappeDesGraphen) frage.set('mappe', mappeDesGraphen);
  if (standDesGraphen) frage.set('stand', standDesGraphen);
  if (platzDesGraphen) frage.set('platz', platzDesGraphen);
  const t = frage.toString();
  return t ? `./graph?${t}` : './graph';
}

/**
 * A0832 (externes Audit 24.11.2026, Befund V2): **ein Lesefehler ist keine leere Mappe.** Bis hierhin
 * gab das Lesen bei 503, abgebrochenem JSON oder einer unlesbaren Datei am Heim-PC (leere Liste mit
 * `satz`) dasselbe zurück wie eine leere Mappe: 0 Graphen. Der Wirt legte dann den fertigen Anfang an,
 * und die automatische Sicherung schrieb ihn über den gesicherten Graph. Jetzt sind es vier Fälle:
 * - `vorhanden`: Graphen gelesen und ins Dokument gelegt;
 * - `leer`: Antwort ok, `graphen: []`, kein `satz` (bestätigt leer, nur hier der Anfang, Entscheid 91);
 * - `nicht_erreichbar`: keine Antwort, oder der Heim-PC bzw. die Brücke sagt 502, 503 oder 504;
 * - `nicht_lesbar`: jede andere Antwort, die keine Liste trägt, oder eine leere Liste mit `satz`.
 */
export type GraphLesung =
  | { art: 'vorhanden'; zahl: number }
  | { art: 'leer' }
  | { art: 'nicht_erreichbar' }
  | { art: 'nicht_lesbar'; satz: string | null };

/** Antworten, mit denen die Brücke oder der Heim-PC sagt, dass dort gerade niemand antwortet. */
const KEINE_ANTWORT = new Set([502, 503, 504]);

/** Der Satz in einer abgewiesenen Antwort (`{"fehler": …}` oder `{"satz": …}`), sonst `null`. */
async function satzDerAntwort(antwort: Response): Promise<string | null> {
  try {
    const sicht = (await antwort.json()) as { fehler?: unknown; satz?: unknown } | null;
    return text(sicht?.fehler) ?? text(sicht?.satz);
  } catch {
    return null;
  }
}

/** Liest den gesicherten Graph vom Heim-PC, legt ihn ins Dokument und sagt, was die Antwort war. */
export async function leseGesichertenGraph(holen: typeof fetch = fetch, suche?: string): Promise<GraphLesung> {
  // OHNE LESBARE ANTWORT (Mappe aus der Adresse gibt es nicht mehr …): gesichert wird trotzdem nur
  // in die verlangte Mappe — der Heim-PC weist ab, statt dass der fertige Anfang eine fremde
  // Mappe überschreibt. Mit `?ordner=` ist die verlangte Mappe die mit diesem Ordnernamen (A0830).
  anfrageNummer += 1;
  mappeDesGraphen = mappeAusAdresse(suche) ?? kennungAusOrdner(ordnerAusAdresse(suche));
  standDesGraphen = null;
  platzDesGraphen = null;
  let antwort: Response;
  try {
    antwort = await holen(leseWeg(suche));
  } catch {
    return { art: 'nicht_erreichbar' };
  }
  if (!antwort.ok) {
    return KEINE_ANTWORT.has(antwort.status) ? { art: 'nicht_erreichbar' } : { art: 'nicht_lesbar', satz: await satzDerAntwort(antwort) };
  }
  let sicht: { graphen?: unknown; mappe?: unknown; stand?: unknown; satz?: unknown } | null;
  try {
    sicht = (await antwort.json()) as typeof sicht;
  } catch {
    return { art: 'nicht_lesbar', satz: null }; // abgebrochenes oder kaputtes JSON
  }
  if (!sicht || typeof sicht !== 'object' || !Array.isArray(sicht.graphen)) return { art: 'nicht_lesbar', satz: null };
  if (sicht.graphen.length === 0) {
    // Der Heim-PC konnte die Datei nicht lesen und sagt es (`satz`): nicht leer, sondern unbekannt.
    const satz = text(sicht.satz);
    if (satz) return { art: 'nicht_lesbar', satz };
    merkeMappe(sicht);
    return { art: 'leer' };
  }
  // Gegenprobe A0832 Runde 2 (Form-Löcher): ein Graph, der sich nicht legen lässt (`null`, ohne Knoten), ist
  // «nicht lesbar», nicht ein Absturz der Seite. Gelegt wird alles oder nichts (`doc.apply` nach dem Abbilden).
  let zahl: number;
  try {
    zahl = legeGraphen(sicht.graphen as VisGraph[]);
  } catch {
    return { art: 'nicht_lesbar', satz: null };
  }
  merkeMappe(sicht);
  return { art: 'vorhanden', zahl };
}

/** Was der Wirt beim Öffnen tut (`registriereGraphOeffnen`); `null`: nur lesen und legen (Proben, KosmoOrbit-Weg). */
let oeffnenImWirt: Omit<GraphOeffnen, 'holen' | 'suche'> | null = null;

/** Der Wirt (`main.tsx`) meldet an, wie er öffnet: Anfang nur bei bestätigt leerer Mappe, Sichern erst nach dem Lesen. */
export function registriereGraphOeffnen(wege: Omit<GraphOeffnen, 'holen' | 'suche'> | null): void {
  oeffnenImWirt = wege;
  jetztSichern = null;
  ungelesen = false;
  lesungGelungen = null;
}

/**
 * Holt den gesicherten Graph vom Heim-PC und legt ihn ins Dokument. Gibt die Zahl zurück. Hat der Wirt
 * sein Öffnen angemeldet (A0832), entscheidet die Art der Antwort über Anfang, Sichern und den Satz
 * mit «Nochmals laden» (`oeffneGesichertenGraph`).
 */
export async function ladeGesichertenGraph(holen: typeof fetch = fetch, suche?: string): Promise<number> {
  const lesung = oeffnenImWirt
    ? await oeffneGesichertenGraph({ ...oeffnenImWirt, holen, ...(suche !== undefined ? { suche } : {}) })
    : await leseGesichertenGraph(holen, suche);
  return lesung.art === 'vorhanden' ? lesung.zahl : 0;
}

/** Wie lange der Satz zum Lesefehler stehen bleibt: solange der Zustand besteht (grösste Frist für `setTimeout`). */
const BLEIBT_STEHEN_MS = 2 ** 31 - 1;

/**
 * Die Sätze bleiben kurz (A0832 Runde 2, Mangel 3): die Karte steht, solange der Fehler besteht, und
 * wächst mit dem Satz nach oben. Bei 1024 x 640 deckte der lange Satz die rechte untere Ecke von
 * «GRAPH-Insel öffnen» in der leeren Ansicht. Du, Grund, nächster Schritt, in zwei bis drei Zeilen.
 */
export const SATZ_GRAPH_NICHT_ERREICHBAR =
  'Der Heim-PC antwortet nicht, dein Graph ist nicht geladen und nichts wird gesichert. Prüfe den Heim-PC, dann «Nochmals laden».';

const SATZ_GRAPH_NICHT_LESBAR =
  'Dein Graph lässt sich nicht lesen, darum wird nichts gesichert. Klick «Nochmals laden»; hilft das nicht, prüfe die Visbox-Seite.';

/** Der Satz zum Lesefehler (Du, Grund, nächster Schritt; der Satz des Heim-PC nur, wenn er einer für Menschen ist). */
export function satzZurLesung(lesung: GraphLesung): string {
  if (lesung.art === 'nicht_erreichbar') return SATZ_GRAPH_NICHT_ERREICHBAR;
  const grund = lesung.art === 'nicht_lesbar' ? satzFuerMenschen(lesung.satz) : null;
  return grund ? `${SATZ_GRAPH_NICHT_LESBAR} Der Heim-PC sagt: ${grund}` : SATZ_GRAPH_NICHT_LESBAR;
}

/**
 * Schliesst den Satz mit «Nochmals laden», falls er noch steht (Wechsel der Mappe, Lesen gelungen). Die
 * Meldung selbst bietet kein Schliessen von aussen; hier der ✕-Knopf ihrer Karte, über den Knopf
 * «Nochmals laden» gefunden. Ohne Seite (Proben ohne DOM) ist das nichts. Liegt die Karte unter zwei
 * neueren verdeckt, gibt es sie auf der Seite gerade nicht: dann noch einmal, bis nichts verdeckt ist (A1494).
 */
let spaeterSchliessen: ReturnType<typeof setTimeout> | undefined;
function schliesseLesefehlerSatz(): void {
  if (typeof document === 'undefined') return;
  clearTimeout(spaeterSchliessen);
  if (document.querySelector('[data-testid="meldung-stapel-hinweis"]')) {
    spaeterSchliessen = setTimeout(schliesseLesefehlerSatz, 500);
  }
  for (const knopf of Array.from(document.querySelectorAll('[data-testid="graph-nochmals-laden"]'))) {
    knopf.closest('.k-meldung')?.querySelector<HTMLButtonElement>('.k-meldung-schliessen')?.click();
  }
}

function zeigeLesefehler(satz: string, nochmals: () => Promise<GraphLesung>): void {
  clearTimeout(spaeterSchliessen); // der neue Satz gilt
  melde(satz, {
    ton: 'fehler',
    dauerMs: BLEIBT_STEHEN_MS,
    aktion: { label: 'Nochmals laden', run: () => void nochmals(), testid: 'graph-nochmals-laden' },
  });
}

export interface GraphOeffnen {
  holen?: typeof fetch;
  suche?: string;
  /** Startet die automatische Sicherung (einmal, nach dem ersten gelungenen Lesen). */
  sichern?: () => void;
  /** Der Satz mit «Nochmals laden» (Vorgabe: eine Meldung, die stehen bleibt). */
  zeigeSatz?: (satz: string, nochmals: () => Promise<GraphLesung>) => void;
  /** Der Speichern-Kreis: «NICHT gesichert», solange der Graph nicht gelesen ist. */
  meldeLage?: (lage: AutosaveLage) => void;
  /** Schliesst den Satz mit «Nochmals laden», sobald gelesen ist (Vorgabe: die Karte schliessen). */
  schliesseSatz?: () => void;
}

/**
 * Was zu tun ist, wenn ein Lesen gelingt, sei es «Nochmals laden» oder das Lesen der neuen Mappe nach
 * «Datei laden …» (`graphDerNeuenMappe`): Sichern starten (einmal), den Kreis von «NICHT gesichert» auf
 * «Gesichert» stellen, den Satz schliessen. `null`: das Öffnen ist nicht angemeldet.
 */
let lesungGelungen: (() => void) | null = null;

/** Steht der Satz zum Lesefehler (A0832)? Dann wird nichts gesichert, und der Wechsel sagt es (A1494). */
let ungelesen = false;
export function graphUngelesen(): boolean {
  return ungelesen;
}

/**
 * A0832: **das Öffnen der Knotenansicht im Wirt.** Nur eine bestätigt leere Mappe bekommt den fertigen
 * Anfang (`legeAnfangBeimOeffnen` erst dann an), und die automatische Sicherung startet erst nach einem
 * gelungenen Lesen. Bei einem Lesefehler steht der Satz mit «Nochmals laden»; gelingt das Lesen
 * dann, liegt der gesicherte Graph im Dokument, und erst danach sichert die Seite (mit Kennung und Stand).
 */
export async function oeffneGesichertenGraph(wege: GraphOeffnen = {}): Promise<GraphLesung> {
  const sichern = wege.sichern ?? (() => void sichereBeiAenderung());
  const zeigeSatz = wege.zeigeSatz ?? zeigeLesefehler;
  const schliesseSatz = wege.schliesseSatz ?? schliesseLesefehlerSatz;
  let sichertSchon = false;
  let fehlerSteht = false;
  const gelungen = (): void => {
    if (!sichertSchon) {
      sichertSchon = true;
      sichern();
    }
    // Mangel 5 (Gegenlesen 19.12.2026): der Kreis sagt nach dem Fehler wieder «Gesichert», nicht erst nach
    // dem nächsten Sichern; der Satz mit «Nochmals laden» geht mit dem Fehler.
    ungelesen = false;
    if (fehlerSteht) {
      fehlerSteht = false;
      wege.meldeLage?.({ stand: 'gesichert', iso: null });
      schliesseSatz();
    }
  };
  // Mangel 4: auch das Lesen der neuen Mappe nach «Datei laden …» beendet den Fehlerzustand.
  lesungGelungen = gelungen;
  const versuche = async (): Promise<GraphLesung> => {
    legeAnfangBeimOeffnen(false);
    const lesung = await leseGesichertenGraph(wege.holen ?? fetch, wege.suche);
    if (lesung.art === 'nicht_erreichbar' || lesung.art === 'nicht_lesbar') {
      fehlerSteht = true;
      ungelesen = true;
      wege.meldeLage?.({ stand: 'fehler', iso: null, grund: 'Der gesicherte Graph ist nicht geladen.' });
      zeigeSatz(satzZurLesung(lesung), versuche);
      return lesung;
    }
    gelungen();
    if (lesung.art === 'leer') {
      legeAnfangBeimOeffnen(true);
      // Die Knotenansicht legt den Anfang bei der nächsten Revision an (`anfangFallsLeer` in VisWorkspace).
      useProject.setState((s) => ({ revision: s.revision + 1 }));
    }
    return lesung;
  };
  return versuche();
}

/** So lange wartet der Wechsel höchstens auf eine Antwort des Heim-PC (A1511, Satz spätestens nach 25 s). */
export const WECHSEL_HOECHSTENS_MS = 20000;

/** Der Graph der neuen Mappe, geholt und noch nirgends gelegt. */
export interface NeuerGraph {
  sicht: { mappe?: unknown; stand?: unknown; platz?: unknown };
  graphen: VisGraph[];
  /** Antwort ok, Liste, kein `satz` bei leerer Liste (A0832 Runde 2). */
  gelesen: boolean;
  /** Der Heim-PC hat abgewiesen oder sagt, dass er den Graph nicht lesen kann. */
  gestoert?: boolean;
}

/** Für den nächsten Tausch: der schon geholte Graph (`neu`) und ob der hiesige mitkommt. */
let vorgemerkt: { neu: NeuerGraph | undefined; mitnehmen: boolean } | undefined;

export function merkeNeuenGraph(neu: NeuerGraph | undefined, mitnehmen = false): void {
  vorgemerkt = { neu, mitnehmen };
}

async function auswerten(antwort: Response): Promise<NeuerGraph> {
  if (!antwort.ok) return { sicht: {}, graphen: [], gelesen: false, gestoert: true };
  const sicht = ((await antwort.json()) as (NeuerGraph['sicht'] & { graphen?: unknown; satz?: unknown }) | null) ?? {};
  const liste = Array.isArray(sicht.graphen) ? (sicht.graphen as VisGraph[]) : [];
  const gestoert = liste.length === 0 && Boolean(text(sicht.satz));
  return { sicht, graphen: liste, gelesen: Array.isArray(sicht.graphen) && !gestoert, gestoert };
}

/**
 * A1511: **zuerst holen, dann tauschen.** Holt den Graph der neuen Mappe, bevor sich in der Ansicht
 * etwas ändert, und wirft mit dem Grund, wenn er nicht kommt oder sich nicht legen lässt (H2: ein
 * kaputter Knoten darf den Graph der bisherigen nicht mitnehmen).
 */
export async function holeNeuenGraph(holen: typeof fetch = fetch, ort?: string, signal?: AbortSignal): Promise<NeuerGraph> {
  const weg = ort ? `./graph?ort=${encodeURIComponent(ort)}` : './graph';
  const neu = await auswerten(await (signal ? holen(weg, { signal }) : holen(weg)));
  if (neu.gestoert) throw new Error('Der Graph der neuen Mappe lässt sich nicht lesen.');
  try {
    neu.graphen.forEach((g) => entzerreGraph(g));
  } catch {
    throw new Error('Der Graph der neuen Mappe lässt sich nicht lesen.');
  }
  return neu;
}

/**
 * Generalprobe 327 (S2, 22.10.2026): **eine andere Mappe, ihr Graph.** Nach «Datei laden …» ist die
 * neue Mappe am Heim-PC die zuletzt geöffnete — der Graph der vorigen blieb aber im Dokument stehen,
 * bis man die Seite neu lud (und eine Änderung daran wäre in die neue Mappe gesichert worden). Jetzt:
 * erst den gesicherten Graph der neuen Mappe holen, dann in EINEM Schritt die alten Graphen
 * herausnehmen und die neuen legen — hat die neue Mappe keinen, den fertigen Anfang (Entscheid 91),
 * wie beim Öffnen. Ohne Rückgängig-Schritt für das Herausnehmen: Es ist der Stand beim Öffnen.
 * Gibt die Zahl der gelegten Graphen zurück (der Anfang zählt als einer).
 *
 * A1511: Ist der Graph vorgemerkt (`merkeNeuenGraph`), wird ohne Warten getauscht. `mitnehmen` (vorher
 * gab es keine lesbare Mappe): Hat die neue keinen Graph, bleibt der hier stehende und wird in sie gesichert.
 */
export async function graphDerNeuenMappe(holen: typeof fetch = fetch): Promise<number> {
  const mitnehmen = vorgemerkt?.mitnehmen ?? false;
  let neu = vorgemerkt?.neu;
  vorgemerkt = undefined;
  if (!neu) {
    // Die alte Mappe gilt nicht mehr — ohne lesbare Antwort sichert die Seite wie bisher (die neue
    // ist am Heim-PC die zuletzt geöffnete), nie in die alte.
    anfrageNummer += 1;
    mappeDesGraphen = null;
    standDesGraphen = null;
    platzDesGraphen = null;
    try {
      neu = await auswerten(await holen('./graph'));
    } catch {
      neu = { sicht: {}, graphen: [], gelesen: false }; // Ohne Antwort: der fertige Anfang.
    }
  }
  anfrageNummer += 1;
  merkeMappe(neu.sicht); // Die neue Mappe ist jetzt die des Graphen, gesichert wird ab hier in sie.
  const { graphen, gelesen } = neu;
  const { doc } = useProject.getState();
  const alt = renderGraphen();
  if (mitnehmen && graphen.length === 0 && alt.length > 0) {
    // A1511, Satz 3: der schon getippte Prompt kommt in die neue Mappe mit.
    if (gelesen) lesungGelungen?.();
    void jetztSichern?.(true).catch(() => {}); // der Speichern-Kreis sagt es selbst
    return alt.length;
  }
  if (alt.length > 0) doc.apply(alt.map((g) => ({ id: g.id, before: g, after: null })));
  if (graphen.length > 0) {
    legeGraphen(graphen);
    useVisRuntime.getState().setAktiverGraphId(graphen[0]!.id);
    // Gelegt, dann erst sichern lassen: der gelesene Stand ist schon gesichert (kein Sichern ohne Änderung).
    if (gelesen) lesungGelungen?.();
    return graphen.length;
  }
  // Bestätigt leer: das Sichern läuft vor dem Anfang an, damit der Anfang gesichert wird (Entscheid 91).
  if (gelesen) lesungGelungen?.();
  useProject.setState((s) => ({ revision: s.revision + 1 }));
  return startGraphAnlegen() ? 1 : 0;
}

/** Das sofortige Sichern der laufenden Sicherung (`null`: keine läuft). */
let jetztSichern: ((erzwingen?: boolean) => Promise<void>) | null = null;

/** Ein Feld übernimmt seinen Text erst beim Verlassen; wer noch darin tippt, hat ihn noch nicht im Graph. */
function verlasseFeld(): void {
  if (typeof document === 'undefined') return;
  const feld = document.activeElement;
  if (feld instanceof HTMLElement && feld.matches('input, textarea, [contenteditable]')) feld.blur();
}

/**
 * A1511: Sichert eine ausstehende Änderung sofort und wartet, bis der Heim-PC sie hat. Vor dem Wechsel
 * in eine andere Mappe, denn danach ist dieser Graph nicht mehr in der Ansicht. Wirft mit dem Grund,
 * wenn es nicht geht.
 */
export async function sichereVorDemWechsel(): Promise<void> {
  if (ungelesen && renderGraphen().length > 0) {
    throw new Error('Ihr Graph liess sich nicht lesen, darum ist nicht gesichert, was du seither gemacht hast.');
  }
  if (!jetztSichern) return;
  let uhr: ReturnType<typeof setTimeout> | undefined;
  const zuLang = new Promise<never>((_, wirf) => {
    uhr = setTimeout(() => wirf(new Error('Der Heim-PC antwortet nicht, deine letzte Änderung ist nicht gesichert.')), WECHSEL_HOECHSTENS_MS);
  });
  try {
    await Promise.race([jetztSichern(), zuLang]);
  } finally {
    clearTimeout(uhr);
  }
}

/**
 * Sichert die Graphen nach jeder Änderung (mit Verzögerung, und nur, wenn sich etwas
 * geändert hat). Gibt eine Abmeldung zurück.
 *
 * A0835 (Audit 24.11.2026, V3): **ein Sichern zur Zeit.** Antwortete der Heim-PC langsam, startete
 * jede weitere Änderung einen eigenen Aufruf gegen denselben Stand; der zweite lief in den 409 des
 * ersten, als hätte ein anderes Gerät gesichert. Jetzt ist je Mappe höchstens ein Aufruf offen.
 * Was sich währenddessen ändert, merkt sich die Seite (`wartet`) und schickt nach der Bestätigung
 * die dann jüngste Fassung mit dem neuen Stand. Nach einem Fehler schickt sie nichts nach — die
 * nächste Änderung versucht es wieder, wie bisher. Eine Antwort, die erst nach dem Wechsel zu einer
 * anderen Mappe kommt (Anfragenummer), lässt Kreis und Stand der jetzigen Mappe in Ruhe.
 */
export function sichereBeiAenderung(
  senden: (rumpf: string) => Promise<unknown> = (rumpf) =>
    fetch(sicherWeg(), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: rumpf,
    }),
  nachMs: number = SICHERN_NACH_MS,
  melde: (lage: AutosaveLage) => void = () => {},
): () => void {
  let zuletzt = JSON.stringify({ graphen: renderGraphen() });
  let uhr: ReturnType<typeof setTimeout> | null = null;
  let gesichertUm: string | null = null;
  // Die Anfragenummer des offenen Aufrufs (`null`: keiner offen).
  let offenFuer: number | null = null;
  let wartet = false;
  let abgemeldet = false;
  // Der offene Aufruf bis zum Ende seiner Antwort, und warum der letzte scheiterte (`sichereVorDemWechsel`).
  let laufend: Promise<void> | null = null;
  let woran = '';
  const sichern = (): void => {
    const rumpf = JSON.stringify({ graphen: renderGraphen() });
    if (rumpf === zuletzt) return;
    if (offenFuer === anfrageNummer) {
      wartet = true; // nach der Bestätigung nachschicken
      return;
    }
    wartet = false;
    zuletzt = rumpf;
    const nummer = anfrageNummer;
    offenFuer = nummer;
    const frei = (): void => {
      if (offenFuer === nummer) offenFuer = null;
    };
    melde({ stand: 'sichert', iso: gesichertUm });
    laufend = senden(rumpf)
      .then(async (antwort) => {
        if (nummer !== anfrageNummer) return frei(); // späte Antwort einer früheren Mappe
        const grund = await abgewiesen(antwort);
        if (grund !== null) throw new Error(grund);
        // Der neue Stand nach dem eigenen Sichern (§231 Nachtrag).
        const neu = await neuerStand(antwort);
        if (nummer !== anfrageNummer) return frei();
        if (neu) standDesGraphen = neu;
        gesichertUm = new Date().toISOString();
        frei();
        melde({ stand: 'gesichert', iso: gesichertUm });
        if (wartet && !abgemeldet) sichern();
      })
      .catch((fehler: unknown) => {
        frei();
        if (nummer !== anfrageNummer) return;
        wartet = false;
        zuletzt = ''; // beim nächsten Mal noch einmal versuchen
        const grund = fehler instanceof Error ? fehler.message : String(fehler);
        // Für den Satz beim Wechsel: keine rohe Meldung des Browsers («Failed to fetch»).
        woran = fehler instanceof TypeError || !grund ? 'Der Heim-PC antwortet nicht.' : grund;
        melde({ stand: 'fehler', iso: gesichertUm, grund });
      });
  };
  const sofort = async (erzwingen = false): Promise<void> => {
    if (uhr) clearTimeout(uhr);
    uhr = null;
    if (erzwingen) zuletzt = '';
    woran = '';
    const offenIst = (): boolean => {
      verlasseFeld();
      return JSON.stringify({ graphen: renderGraphen() }) !== zuletzt;
    };
    // Was während des Wartens dazukommt, geht gleich hinterher. Schluss ist erst, wenn etwas scheitert
    // oder kein Aufruf und keine Änderung mehr offen ist.
    verlasseFeld();
    let gewartet: Promise<void> | null;
    do {
      sichern();
      gewartet = offenFuer === anfrageNummer ? laufend : null;
      await gewartet;
    } while (!woran && ((offenFuer === anfrageNummer && gewartet !== laufend) || offenIst()));
    if (offenIst()) throw new Error(`Deine letzte Änderung ist nicht gesichert. ${woran}`.trim());
  };
  jetztSichern = sofort;
  const abmelden = useProject.subscribe((s, vorher) => {
    if (s.revision === vorher.revision) return;
    if (uhr) clearTimeout(uhr);
    uhr = setTimeout(() => {
      uhr = null;
      sichern();
    }, nachMs);
  });
  return () => {
    abgemeldet = true;
    if (jetztSichern === sofort) jetztSichern = null;
    if (uhr) clearTimeout(uhr);
    abmelden();
  };
}

/** Der Stand aus der Antwort auf das Sichern (`{gesichert, stand}`) — `null`: keiner. */
async function neuerStand(antwort: unknown): Promise<string | null> {
  const a = antwort as { clone?: () => { json: () => Promise<unknown> } } | null;
  if (!a || typeof a.clone !== 'function') return null;
  try {
    return text(((await a.clone().json()) as { stand?: unknown } | null)?.stand);
  } catch {
    return null;
  }
}

/** Der Grund, wenn der Heim-PC das Sichern abwies (eine Antwort mit `ok: false`), sonst `null`. */
async function abgewiesen(antwort: unknown): Promise<string | null> {
  const a = antwort as { ok?: unknown; status?: unknown; text?: () => Promise<string> } | null;
  if (!a || typeof a !== 'object' || a.ok !== false) return null;
  let satz = '';
  try {
    satz = typeof a.text === 'function' ? (await a.text()).trim() : '';
  } catch {
    satz = '';
  }
  // Der Satz des Heim-PC steht als `{"fehler": …}` (z. B. 409 «anderes Gerät …»).
  try {
    const fehler = (JSON.parse(satz) as { fehler?: unknown } | null)?.fehler;
    if (typeof fehler === 'string' && fehler.trim() !== '') satz = fehler.trim();
  } catch {
    /* kein JSON: der Text selbst */
  }
  // Ein kurzer Satz (wie der der App ohne Heim-PC) wird gezeigt, eine Fehlerseite nicht.
  return satz && satz.length <= 200 && !satz.startsWith('<') ? satz : `Der Heim-PC hat nicht gesichert (Antwort ${String(a.status)}).`;
}
