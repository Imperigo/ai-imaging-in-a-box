/**
 * Visbox-eigen — das Gebäude der offenen Mappe in die Knotenansicht (E26, 24.09.2026).
 *
 * In KosmoOrbit baut man das Gebäude im Entwurf, und das Vis-Werkzeug exportiert es als glb.
 * In Visbox kommt es fertig aus der Mappe. Diese Datei holt es vom Visbox-Server und legt es
 * an die zwei Stellen, an denen das kopierte Werkzeug danach fragt:
 *
 * 1. `setzeModellGlb` — der Stellvertreter `exportGlb` gibt diese Bytes weiter, wenn ein
 *    Render bestellt wird. Das Modell geht also **unverändert** an die Rechnung.
 * 2. Ein Geschoss und ein Bauteil «Hüllbox des Modells aus der Mappe» im Dokument. Das
 *    Werkzeug sperrt den Render, solange das Dokument 0 Bauteile hat (`szeneBauteileAnzahl`),
 *    und das zu Recht. Die Hüllbox ist kein erfundenes Bauteil, sondern der gemessene Umriss
 *    des Gebäudes (`aiimaging.glbbox.bauwerksbox`); gerendert wird sie nicht — gerendert
 *    wird das glb aus Punkt 1.
 *
 * 3. Seit Entscheid 90 (14.10.2026, Blatt 21) die **Lade-Fähigkeit des Modell-Knotens**
 *    (`ladeWirt`, registriert in `main.tsx`): «Datei laden …» schickt die Datei an
 *    `POST ./modell-laden`; der Server legt daneben eine Mappe an (oder eine neue Fassung in
 *    derselben) und wandelt im Hintergrund um. Hier wird nachgefragt, bis es fertig ist, und
 *    danach die neue Mappe geladen — sie ist am Server jetzt die zuletzt geöffnete.
 *
 * 4. Seit Entscheid 92 (14.10.2026, Blatt 23) die **Standpunkte des Heim-PCs** für die
 *    Auto-Kamera (`registriereHeimStandpunkte`): dieselben drei Richtungen, die der Abholer ohne
 *    mitgeschickte Kameras rechnet, als Vorschau — der Auftrag bleibt `cameras: 'auto'`.
 *
 * 4a. Seit dem Bauplan «Neue Knoten» (Entscheide 109/113 (3), 21.10.2026) die **Standpunkte mit
 *    den Einstellungen des Knotens «Kamera»** (`standpunkteAbfrageDerMappe`, registriert in
 *    `main.tsx`): `GET ./standpunkte?richtungen=…&augenhoehe=…&brennweite=…&fuellt=…|abstand=…
 *    &perspektive=…` — dieselbe Rechnung, die der Heim-PC mit `cameras_auto` fährt
 *    (`knotenweg.standpunkte_abfrage`). Die Kegel im 3D-Fenster des Knotens kommen daher.
 *
 * 5. Seit Entscheiden 95/95a (14.10.2026, Blatt 25) die **Skizzen-Quelle** für den Knoten «Skizze
 *    vom iPad» (`skizzenQuelleDerMappe`, registriert in `main.tsx`): die Liste aus `GET ./mappe`
 *    (Feld `skizzen`, die neueste zuerst, `knotenweg.skizzen_der_mappe`), das Bild aus
 *    `GET ./skizze?name=…` — beides für die Mappe dieser Seite (`?ordner=`, sonst die zuletzt
 *    geöffnete). Nach jedem Laden einer Mappe wird die Liste neu gelesen.
 *
 * 6. Seit dem Video-Befund L4-4 (21.10.2026, Blatt «Blick zur Kamera») die **gesicherten Blicke**
 *    für den Reiter «Blick» am Knoten «Kamera» (`registriereBlickQuelle`): die von Hand gesetzten
 *    Standpunkte der Bilder der Mappe (Feld `blicke`, `knotenweg.blicke_der_mappe`) — auch der eines
 *    Bildes unter einer Skizze vom iPad. Umgerechnet in glTF-Achsen; der Bildwinkel aus der Brennweite.
 *
 * Und die Brücke: Auf dieser Seite ist der Visbox-Server die Brücke. `vis-jobs.ts` liest ihre
 * Adresse aus `localStorage['kosmo.bridge']`; sie wird hier auf `/bruecke` desselben Servers
 * gesetzt. Andere Adressen gehören zu KosmoOrbit und haben in diesem Ursprung nichts zu tun.
 */
import { newId, setzeModellGlb, type FreeMesh, type Storey } from '@kosmo/kernel';
import { melde as meldeUnten } from '@kosmo/ui';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import {
  geltendesModell,
  modellLadeStand,
  setzeModellLadeZustand,
  setzeHochachse,
  type Hochachse,
  type HochachseFrage,
  type ModellLadeWirt,
  type ModellLadeZustand,
} from '../../kosmo-orbit/src/modules/vis/modell-laden';
import {
  gehoertZumGraph,
  graphHatMappe,
  graphMappe,
  graphUngelesen,
  holeNeuenGraph,
  merkeNeuenGraph,
  sichereVorDemWechsel,
  WECHSEL_HOECHSTENS_MS,
  type NeuerGraph,
} from './graph-sichern';
import {
  registriereHeimStandpunkte,
  registriereStandpunkteAbfrage,
  registriereStandpunkteNachgezogen,
  standpunkteSuchteil,
  type HeimStandpunkte,
  type StandpunkteAbfrage,
} from '../../kosmo-orbit/src/modules/vis/heim-standpunkte';
import { registriereBlickQuelle, type WaehlbarerBlick } from '../../kosmo-orbit/src/modules/vis/blick-quelle';
import {
  aktualisiereSkizzen,
  type Skizze,
  type SkizzenQuelle,
} from '../../kosmo-orbit/src/modules/vis/skizze-quelle';
import type { SkizzenAnlage } from '../../kosmo-orbit/src/modules/vis/vis-jobs';

export interface MappeAntwort {
  name: string | null;
  /** A1423: Kennzeichen dieser Mappe am Heim-PC, ohne Pfad; beim Laden geht es zurück. */
  ort?: string;
  glb: boolean;
  /** Welt, Meter, Z oben: [[xmin, ymin, zmin], [xmax, ymax, zmax]]. */
  huellbox_m: [[number, number, number], [number, number, number]] | null;
  /** A1617: womit dieses Modell gerechnet wird; `null`: Niemand hat es gesagt, dann gilt Y. */
  hochachse: string | null;
  /** A1617: womit sie vor dem ersten Wechsel gerechnet hat; fehlt, wenn es nie einen gab. */
  hochachse_zuerst?: 'Y' | 'Z' | null;
  /** A1617: der Abdruck des Modells; geht mit der Wahl der Hochachse zurück. */
  glb_abdruck?: { art: string; groesse_byte: number; summe: string } | null;
  /** Warum etwas fehlt — für einen Menschen; leer, wenn nichts fehlt. */
  grund: string;
  /** Fachvermerk der Hüllbox (welche Regel das Gelände getrennt hat) — nicht zum Anzeigen. */
  huellbox_vermerk: string;
  /** Entscheid 90: Name des Mappen-Ordners, Herkunft («IFC», «glb» …), Fassung, Teile mit
   *  Geometrie in der glb (`null`: nicht gelesen). */
  mappe?: string;
  herkunft?: string | null;
  fassung?: number;
  bauteile?: number | null;
  /** Entscheid 92: die drei Standpunkte, die der Heim-PC ohne mitgeschickte Kameras rechnet
   *  (`knotenweg.heim_standpunkte`) — `null` ohne Modell. */
  standpunkte?: HeimStandpunkte | null;
  /** Entscheide 95/95a: die Skizzen der Mappe, die neueste zuerst (ohne verworfene). */
  skizzen?: (Skizze & { bildstand?: string | null })[];
  /** L4-4: die von Hand gesetzten Standpunkte der Bilder, der neueste zuerst (Welt, Meter, Z oben). */
  blicke?: MappenBlick[];
  /** Schritt 3: `true`, wenn die Mac-App die Mappe aus einem Ordner am Mac beantwortet. */
  am_mac?: boolean;
  /** Befund «Andere Datei» (0.3.67): der Zwilling am Heim-PC, von dem das Modell der Mappe am Mac
   *  zuletzt kam (`Macmappe.heimMappe`) — `null` ohne Zwilling. */
  heim_mappe?: string | null;
  /** A0004: Ist die glb der Mappe nach dem letzten Speichern von Hand ersetzt worden?
   *  `satz` ist nur bei `stand: 'geaendert'` gefüllt — der Hinweis am Modell-Knoten. */
  glb_stand?: { stand: string; satz: string } | null;
  /** A0270: Die Auskunft (Bauteile, Hüllbox) ist am Mac aus der liegenden Datei nachgezogen; der Heim-PC
   *  rechnet für diese Mappe keine Standpunkte, bis die Datei über «Andere Datei …» geladen ist. */
  auskunft_nachgezogen?: boolean;
  /** A1481: Nach dem Ersetzen passen Datei und Angabe zur Hochachse nicht zusammen, sonst `null`. */
  oben?: HochachseFrage | null;
}

/** Ein Standpunkt eines Bildes der Mappe, wie `knotenweg.blicke_der_mappe` ihn nennt. */
export interface MappenBlick {
  /** `bild:<Bild>` — stabil, auch wenn der Titel sich ändert (der Knoten hält die Kennung). */
  id?: string;
  name: string;
  bild: string;
  auge: [number, number, number];
  blick_auf: [number, number, number];
  brennweite_mm: number;
  erzeugt?: string | null;
}

/** Am Knoten, wenn die Mappe keinen gesetzten Standpunkt hat. */
export const KEIN_MAPPEN_BLICK_SATZ =
  'Diese Mappe hat noch keinen gesetzten Standpunkt — ein Bild, dessen Standpunkt am Grundriss gesetzt wurde, bringt ihn hierher.';

/** Die Blicke der Mappe für den Knoten «Kamera»: Heim-PC (Z oben) → glTF (Y oben), Bildwinkel waagrecht (36 mm). */
export function blickeAusMappe(blicke: readonly MappenBlick[] | undefined): WaehlbarerBlick[] {
  const gltf = (p: readonly number[]): [number, number, number] => [p[0]!, p[2]!, -p[1]!];
  return (blicke ?? []).flatMap((b) => {
    if (!Array.isArray(b.auge) || !Array.isArray(b.blick_auf) || !(b.brennweite_mm > 0)) return [];
    const fov = (2 * Math.atan(36 / (2 * b.brennweite_mm)) * 180) / Math.PI;
    return [{ id: b.id ?? `bild:${b.bild}`, name: b.name, herkunft: 'Mappe', position: gltf(b.auge), target: gltf(b.blick_auf), fov: Math.round(fov * 1000) / 1000 }];
  });
}

/** Der Stand des Ladens, wie `GET ./modell-laden` ihn meldet (`oberflaeche/server.py`). */
export interface LadeStand {
  kennung: string;
  stand: 'laeuft' | 'geladen' | 'fehler';
  datei: string;
  satz: string;
  schritt: string | null;
  seit_s: number;
  mappe?: string | null;
  /** A1584: das Kennzeichen dieser Mappe, dasselbe wie in `./mappe`. */
  ort?: string;
  herkunft?: string | null;
  fassung?: number | null;
  bauteile?: number | null;
  ersetzt?: boolean;
  /** Der Name der Mappe am Mac, aus der geladen wurde (`X-Mappe-Am-Mac`, Befund 304 B1). */
  am_mac?: string;
  /** A1339: die Kennung der Rückfrage «gleicher Name, anderer Inhalt», wenn dieses Laden sie stellte. */
  frage?: string | null;
  /** A1423: ebenso, wenn die Datei an der offenen Mappe vorbeiginge. */
  frage_mappe?: string | null;
  /** A1339: Die neue Mappe zu einer Datei vom Mac liegt nur am Heim-PC, die offene am Mac bleibt. */
  nur_am_heim_pc?: boolean;
  /** A1423: Die Mappe, die vor diesem Laden offen war, wenn das Modell in einer anderen liegt. */
  vorher?: string | null;
}

export interface LadeSicht {
  formate: string[];
  annehmen: string;
  hoechstens_mb: number;
  laden: LadeStand | null;
  /** Die offene Rückfrage (A1339), dieselbe wie auf der Web-Seite. */
  rueckfrage?: { kennung: string; datei: string; mappe: string; fassung: number; neue_mappe: string;
    /** A1423: `andere_mappe`, wenn die offene Mappe anders heisst als die Datei. */
    art?: string; vorhanden?: { mappe: string; fassung: number } | null } | null;
}

/** Läuft die Seite auf dem Visbox-Server (unter `/knoten/`) bzw. in der Mac-App
 *  (`visbox://app/knoten/`, derselbe Pfad) — oder im Entwicklungsserver? */
export function aufDemVisboxServer(pfad: string = location.pathname): boolean {
  return pfad === '/knoten' || pfad.startsWith('/knoten/');
}

/**
 * Die Adresse der Brücke: `/bruecke` am selben Ort wie die Seite. **Aus der Adresse der Seite
 * gebaut, nicht aus `location.origin`** («Visbox eigenständig», Schritt 1, 20.10.2026): In der
 * Mac-App kommt die Seite über ein eigenes Adressschema (`visbox://app/knoten/`), und für ein
 * solches Schema darf ein Browser den Ursprung «null» nennen — `null/bruecke` wäre keine
 * Adresse. Am Heim-PC ergibt beides dasselbe (`https://…:8443/bruecke`).
 */
export function brueckenAdresse(seite: string = location.href): string {
  return new URL('/bruecke', seite).href;
}

/** Das eigene Adressschema der Mac-App (`Kern/Knotenwege.swift`, `schema`). */
export const EIGENES_SCHEMA = 'visbox:';

export function imEigenenSchema(protokoll: string = location.protocol): boolean {
  return protokoll === EIGENES_SCHEMA;
}

/**
 * Schritt 1 von «Visbox eigenständig»: Im eigenen Adressschema reicht die Mac-App jede Anfrage
 * selbst an den Heim-PC weiter. WebKit gibt ihr den Rumpf aber nur **als fertige Bytes** sicher
 * mit — ein Formular mit Datei-Teil (das Modell beim Bestellen, die Datei bei «Datei laden …»)
 * kann unterwegs leer werden. Darum macht dieser Umschlag aus jedem Rumpf, der keine Bytes und
 * kein Text ist, vorher Bytes: mit demselben `Content-Type` (samt `boundary`), den der Browser
 * dem Formular gegeben hätte. Am Heim-PC (https) wird er nicht eingesetzt.
 */
export function koerperAlsBytes(roh: typeof fetch): typeof fetch {
  return async (eingabe: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const rumpf = init?.body;
    if (rumpf == null || typeof rumpf === 'string' || rumpf instanceof ArrayBuffer || ArrayBuffer.isView(rumpf)) {
      return roh(eingabe, init);
    }
    const verpackt = new Response(rumpf as BodyInit);
    const typ = verpackt.headers.get('content-type');
    const bytes = await verpackt.arrayBuffer();
    const koepfe = new Headers(init?.headers);
    if (typ && !koepfe.has('content-type')) koepfe.set('content-type', typ);
    return roh(eingabe, { ...init, headers: koepfe, body: bytes });
  };
}

/**
 * Schritt 2 von «Visbox eigenständig» (Entscheid 103b, 20.10.2026): **ohne Rechner ein Satz am
 * Render-Knoten, keine Zahl.** Ohne Heim-PC antwortet die Mac-App auf die Render-Wege der Brücke
 * sofort mit 503 (kein Heim-PC eingerichtet) bzw. 502 (nicht erreicht) und einem Satz in der Form
 * des Servers (`{"fehler": satz}`, `Kern/Knotenwege.swift`). Der wörtlich übernommene Render-Weg
 * (`vis-jobs.ts`) liest bei einer solchen Antwort nur die Zahl, und am Knoten stünde «Bridge
 * antwortet mit: 503».
 *
 * Statt die Kopie anzufassen, macht dieser Umschlag aus **genau dieser** Antwort einen Fehler mit
 * dem Satz. `bridgeBescheid` gibt einen Fehler ohne Status und ohne Netzfehler wörtlich weiter
 * (Art `roh`) — so steht der Satz der App am Knoten und in der Meldung. Eng gefasst: nur im
 * eigenen Schema (`main.tsx`), nur auf `/bruecke/jobs…` (Bestellen, Abfragen, Freigeben,
 * Abbrechen, Bilder), nur 502/503, nur mit lesbarem Satz. Alles andere — auch 401/403, die
 * `bridgeBescheid` selbst deutet — geht unverändert durch.
 */
/*
 * Fund D (Mac-Demolauf 0.3.34, 22.10.2026): auch **400** — der Heim-PC weist einen Auftrag mit Satz ab
 * (`knotenweg.KnotenwegError`, z. B. «Die Skizze … steht nicht (mehr) in der Mappe»), und am Knoten
 * stand nur «Bridge antwortet mit: 400». Nicht 409/422: dort reicht die Kopie bei einer Variante ohne
 * Modell das Modell nach (`MODELL_NACHREICHEN_BEI`) und braucht die Antwort selbst.
 */
export const BRUECKE_SATZ_STATUS: readonly number[] = [400, 502, 503];
export const BRUECKE_SATZ_PFAD = '/bruecke/jobs';

export function brueckeSagtDenSatz(roh: typeof fetch, seite: () => string = () => location.href): typeof fetch {
  return async (eingabe: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const antwort = await roh(eingabe, init);
    if (!BRUECKE_SATZ_STATUS.includes(antwort.status)) return antwort;
    const adresse = typeof eingabe === 'string' || eingabe instanceof URL ? String(eingabe) : eingabe.url;
    let pfad: string;
    try {
      pfad = new URL(adresse, seite()).pathname;
    } catch {
      return antwort;
    }
    if (pfad !== BRUECKE_SATZ_PFAD && !pfad.startsWith(`${BRUECKE_SATZ_PFAD}/`)) return antwort;
    let satz: unknown;
    try {
      satz = (JSON.parse(await antwort.clone().text()) as { fehler?: unknown }).fehler;
    } catch {
      return antwort;
    }
    if (typeof satz !== 'string' || satz.trim() === '') return antwort;
    throw new Error(satz);
  };
}

/** Die Mappe, deren Modell gerade bereitliegt (`setzeModellGlb`), also das, was eine Bestellung mitnimmt. */
let modellVon: { mappe: MappeAntwort; glb: ArrayBuffer | null } | null = null;

function legeModell(mappe: MappeAntwort, glb: ArrayBuffer | null): void {
  modellVon = { mappe, glb };
  setzeModellGlb(glb);
  setzeHochachse(achsenDerMappe(mappe));                       // A1617: Beides gilt gleich lang.
}

export const SATZ_NOCH_NICHT_GELESEN = 'Nichts bestellt: Die Mappe ist hier noch nicht gelesen. Warte, bis ihr Modell da ist.';
/** Ein Wechsel ist abgebrochen, die neue Mappe hier nicht gelesen. */
let nichtGelesen = false;
export const SATZ_ERST_LESEN =
  'Nichts bestellt: Die neue Mappe ist hier noch nicht gelesen. Zuerst am Modell-Knoten «Nochmals versuchen» oder die Ansicht neu laden.';
export const SATZ_INZWISCHEN_GEWECHSELT = 'Nichts bestellt: Inzwischen ist hier ein anderes Modell offen. Bestelle noch einmal.';
export const SATZ_NICHT_DIESELBE_MAPPE =
  'Nichts bestellt: Modell und Graph dieser Ansicht gehören nicht zur selben Mappe. Öffne die Mappe auf der Visbox-Seite und von dort die Knotenansicht.';

/** Ist das Modell in der Bestellung noch das, das hier bereitliegt? */
async function traegtDiesesModell(rumpf: BodyInit | null | undefined, glb: ArrayBuffer | null): Promise<boolean> {
  const teil = rumpf instanceof FormData ? rumpf.get('model') : null;
  if (!(teil instanceof Blob)) return true; // eine Variante: ihr Modell liegt schon beim Heim-PC
  if (!glb || teil.size !== glb.byteLength) return false;
  const bestellt = new Uint8Array(await teil.arrayBuffer());
  const hier = new Uint8Array(glb);
  return bestellt.every((b, i) => b === hier[i]);
}

/**
 * A1584: **Eine Bestellung nennt die Mappe, deren Modell sie trägt** (`POST /bruecke/jobs?ort=…`). Der
 * Heim-PC nahm sonst die zuletzt geöffnete, und das ist nach einem abgebrochenen Wechsel schon die neue:
 * Der Auftrag trug ihren Namen und das alte Modell. Das Kennzeichen kommt aus der gelesenen Mappe, nie
 * aus der Adresse. Findet der Heim-PC sie nicht (410), steht sein Satz am Render-Knoten.
 *
 * Mit einer Mappe am Mac nennt die App sie selbst (`X-Mappe-Am-Mac`), hier ändert sich nichts.
 */
export function bestellungNenntDieMappe(roh: typeof fetch, seite: () => string = () => location.href): typeof fetch {
  return async (eingabe: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const adresse = new URL(typeof eingabe === 'string' || eingabe instanceof URL ? String(eingabe) : eingabe.url, seite());
    if (init?.method !== 'POST' || adresse.pathname !== BRUECKE_SATZ_PFAD) return roh(eingabe, init);
    if (!modellVon) throw new Error(SATZ_NOCH_NICHT_GELESEN);
    const { mappe, glb } = modellVon;
    if (mappe.am_mac) return roh(eingabe, init);
    if (!mappe.ort) {
      // Ein älterer Heim-PC gibt kein Kennzeichen und nähme nach einem Abbruch die neue Mappe.
      if (nichtGelesen) throw new Error(SATZ_ERST_LESEN);
      return roh(eingabe, init);
    }
    if (!(await traegtDiesesModell(init.body, glb))) throw new Error(SATZ_INZWISCHEN_GEWECHSELT);
    if (!(await gehoertZumGraph(mappe.ort, init.signal ?? undefined))) throw new Error(SATZ_NICHT_DIESELBE_MAPPE);
    adresse.searchParams.set('ort', mappe.ort);
    const antwort = await roh(adresse.href, init);
    if (antwort.status === 410) throw new Error(await fehlerSatz(antwort));
    return antwort;
  };
}

export function brueckeAufDiesenServer(): void {
  window.fetch = bestellungNenntDieMappe(window.fetch.bind(window));
  try {
    localStorage.setItem('kosmo.bridge', brueckenAdresse());
  } catch {
    // Ohne Speicher bleibt die Vorgabe der Kopie (localhost:8600) — der Render-Knoten sagt
    // dann selbst, dass keine Brücke antwortet.
  }
}

/** Die acht Ecken und zwölf Dreiecke eines Quaders — Millimeter, ganzzahlig, nach aussen. */
export function huellboxAlsNetz(box: [[number, number, number], [number, number, number]]): {
  positions: number[];
  faces: number[];
} {
  const [[x0, y0, z0], [x1, y1, z1]] = box.map((p) => p.map((m) => Math.round(m * 1000))) as [
    [number, number, number],
    [number, number, number],
  ];
  const positions = [
    x0, y0, z0, x1, y0, z0, x1, y1, z0, x0, y1, z0,
    x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1,
  ];
  const faces = [
    0, 2, 1, 0, 3, 2, // unten
    4, 5, 6, 4, 6, 7, // oben
    0, 1, 5, 0, 5, 4,
    1, 2, 6, 1, 6, 5,
    2, 3, 7, 2, 7, 6,
    3, 0, 4, 3, 4, 7,
  ];
  return { positions, faces };
}

/** Generalprobe 327 (S2): die Mappe, die `ladeMappe` zuletzt gelegt hat (`undefined`: noch keine). */
let offeneMappe: string | null | undefined;
/** Gegenprobe 328 (S9): der Name der offenen Mappe — Stamm des Dateinamens beim «Exportieren» (`null`: keine). */
export function offeneMappeName(): string | null {
  return offeneMappe ?? null;
}
/** Befund «Andere Datei» (Mac 0.3.67): die Antwort von `./mappe`, die `ladeMappe` zuletzt gelegt hat —
 *  daraus liest `verfolge`, ob die Mappe am Mac das neue Modell wirklich hat. */
let offeneAntwort: MappeAntwort | null = null;
export function offeneMappeAntwort(): MappeAntwort | null {
  return offeneAntwort;
}
/** Was nach dem Laden einer ANDEREN Mappe geschieht — der Wirt meldet es an (`main.tsx`: ihr Graph). */
let beiAndererMappe: (() => Promise<unknown>) | null = null;

/** Der Wirt meldet an, was beim Wechsel zu einer anderen Mappe geschieht (`null`: nichts). */
export function registriereMappenWechsel(folge: (() => Promise<unknown>) | null): void {
  beiAndererMappe = folge;
}

/** Was `ladeMappe` ins Dokument gelegt hat — damit eine neue Mappe es ersetzt, statt eine
 *  zweite Hüllbox daneben zu stellen. */
let gelegt: { geschoss: Storey; huelle: FreeMesh } | null = null;

function raeumeGelegtes(): void {
  if (!gelegt) return;
  const { doc } = useProject.getState();
  doc.apply([
    { id: gelegt.huelle.id, before: gelegt.huelle, after: null },
    { id: gelegt.geschoss.id, before: gelegt.geschoss, after: null },
  ]);
  gelegt = null;
}

/** A1617: Ohne Angabe rechnet der Heim-PC mit Y. */
function achsenDerMappe(mappe: MappeAntwort): Hochachse {
  const jetzt = mappe.hochachse === 'Z' ? 'Z' : 'Y';
  return { jetzt, zuerst: mappe.hochachse_zuerst ?? jetzt };
}

/** Der Zustand des Modell-Knotens aus der Antwort von `./mappe` (Entscheid 90). */
export function zustandAusMappe(mappe: MappeAntwort): ModellLadeZustand {
  if (!mappe.glb) return { stand: 'leer', ...(mappe.grund ? { satz: mappe.grund } : {}) };
  return {
    stand: 'geladen',
    bauteile: mappe.bauteile ?? null,
    herkunft: mappe.herkunft ?? 'glb',
    mappe: mappe.mappe ?? mappe.name ?? '',
    ...(mappe.fassung ? { fassung: mappe.fassung } : {}),
    ...(mappe.glb_stand?.satz ? { satz: mappe.glb_stand.satz } : {}),
    ...(mappe.oben ? { oben: mappe.oben } : {}),
  };
}

/**
 * A0468 (M06, UI-Kehraus 20.11.2026): Ohne Projekt in der Mappe sagte die Meldung den Satz des Kerns wörtlich —
 * «In /tmp/… liegt kein Projekt (projekt.json fehlt). Ein neues legt `neu()` an.»: ein Pfad des Heim-PC (Regel 3:
 * er trägt den Rechnernamen nach aussen), ein Dateiname und ein Funktionsaufruf statt eines Satzes für Menschen.
 * Ein 404 von `./mappe` heisst für die Knotenansicht immer dasselbe: Es ist keine Mappe mit Projekt offen. Der
 * nächste Schritt ist echt: «Datei laden …» im Modell-Knoten legt am Heim-PC eine Mappe an (gemessen 20.11.2026).
 */
export const SATZ_OHNE_MAPPE =
  'Noch keine Mappe mit Modell offen. Im Knoten «Modell» auf «Datei laden …» klicken und eine Datei wählen, dann legt der Heim-PC die Mappe an.';

/** Wenn der Heim-PC keinen Satz für Menschen schickt (Pfad, Programmtext, Fehlerseite) oder gar nicht antwortet. */
export const SATZ_MAPPE_NICHT_LESBAR =
  'Die Mappe lässt sich gerade nicht öffnen. Die Visbox-Seite (Palette am Logo) zeigt, woran es liegt.';

/** Was nicht in eine Meldung gehört: Plattenpfade, Code in Backticks, Funktionsaufrufe, Optionen, Fehlerseiten. */
const PROGRAMMTEXT = /(^|[\s(«"'])(\/|~\/|[A-Za-z]:\\)\S|`|\b[A-Za-z_][\w.]*\(\)|(^|\s)--[a-z]|<[a-z!]|\b[\w-]+\.(json|py|ts|tsx)\b|Errno|Traceback|Error:/;

/** Der Satz des Heim-PC, wenn er einer für Menschen ist — sonst `null`. */
export function satzFuerMenschen(satz: string | null | undefined): string | null {
  const s = (satz ?? '').trim();
  if (s === '' || s.length > 240 || PROGRAMMTEXT.test(s)) return null;
  return s;
}

/**
 * Der Satz zu einer Antwort von `./mappe`, die nicht «ok» ist (`ladeMappe`): der des Heim-PC, wenn er einer für
 * Menschen ist (etwa «Eine Mappe «…» gibt es auf diesem Heim-PC nicht.»), sonst bei 404 `SATZ_OHNE_MAPPE` (kein
 * Projekt, kein Ordner) und bei allem anderen `SATZ_MAPPE_NICHT_LESBAR`.
 */
export async function satzZurMappenAntwort(antwort: Response): Promise<string> {
  const text = await antwort.text().catch(() => '');
  let satz: string | null | undefined = text;
  try {
    satz = (JSON.parse(text) as { fehler?: string }).fehler;
  } catch {
    // kein JSON: der Text selbst (eine Fehlerseite fällt in `satzFuerMenschen` durch)
  }
  return satzFuerMenschen(satz) ?? (antwort.status === 404 ? SATZ_OHNE_MAPPE : SATZ_MAPPE_NICHT_LESBAR);
}

/** Die Mappe mit ihrem Modell, geholt und noch nirgends gelegt (A1511). `glb: null`: nicht da. */
export interface GeholteMappe {
  mappe: MappeAntwort;
  glb: ArrayBuffer | null;
}

/**
 * Liest die Antwort ganz und bricht erst ab, wenn `WECHSEL_HOECHSTENS_MS` lang nichts mehr kommt: Ein
 * grosses Modell darf langsam sein, ein stummer Heim-PC nicht.
 */
async function liesGanz(weg: string): Promise<{ antwort: Response; rumpf: ArrayBuffer | null }> {
  const abbruch = new AbortController();
  let uhr: ReturnType<typeof setTimeout> | undefined;
  let gibAuf: (fehler: Error) => void = () => {};
  const zuLang = new Promise<never>((_, wirf) => (gibAuf = wirf));
  const stelle = () => {
    clearTimeout(uhr);
    uhr = setTimeout(() => {
      gibAuf(new Error('Der Heim-PC antwortet nicht.'));
      abbruch.abort();
    }, WECHSEL_HOECHSTENS_MS);
  };
  const lies = async () => {
    stelle();
    const antwort = await fetch(weg, { signal: abbruch.signal });
    if (!antwort.ok) return { antwort, rumpf: null };
    const leser = antwort.body?.getReader?.();
    if (!leser) return { antwort, rumpf: await antwort.arrayBuffer() };
    const teile: Uint8Array[] = [];
    for (let teil = await leser.read(); !teil.done; teil = await leser.read()) {
      teile.push(teil.value);
      stelle();
    }
    const ganz = new Uint8Array(teile.reduce((n, t) => n + t.byteLength, 0));
    teile.reduce((ab, t) => (ganz.set(t, ab), ab + t.byteLength), 0);
    return { antwort, rumpf: ganz.buffer };
  };
  try {
    return await Promise.race([lies(), zuLang]);
  } finally {
    clearTimeout(uhr);
  }
}

const SATZ_NEUE_NICHT_ZU_FINDEN = 'Der Heim-PC findet die neue Mappe nicht mehr, vermutlich wurde er neu gestartet.';

async function liesMappe(weg: string): Promise<MappeAntwort> {
  const { antwort, rumpf } = await liesGanz(weg);
  if (!antwort.ok) throw new Error(await satzZurMappenAntwort(antwort));
  return JSON.parse(new TextDecoder().decode(rumpf!)) as MappeAntwort;
}

/**
 * A1511: holt die Mappe und ihr Modell, ohne die Ansicht zu ändern. Wirft mit dem Grund, wenn es nicht geht.
 *
 * A1584: `ort` ist das Kennzeichen der Mappe, in die geladen wurde. Die zuletzt geöffnete ist es nicht
 * sicher: Ein anderes Gerät kann seither eine geöffnet haben, und zwischen Abbruch und neuem Versuch liegt
 * beliebig viel Zeit. Nach einem Neustart kennt der Heim-PC das Kennzeichen nicht mehr; dann kommt eine
 * andere zurück, und die Ansicht wechselt nicht.
 */
export async function holeMappe(ort?: string): Promise<GeholteMappe> {
  const mappe = await liesMappe(ort ? `./mappe?ort=${encodeURIComponent(ort)}` : './mappe');
  if (ort && mappe.ort !== ort) throw new Error(SATZ_NEUE_NICHT_ZU_FINDEN);
  if (!mappe.glb) return { mappe, glb: null };
  const modell = await liesGanz(mappe.ort ? `./modell.glb?ort=${encodeURIComponent(mappe.ort)}` : './modell.glb');
  if (!modell.antwort.ok) throw new Error('Das Modell der neuen Mappe liess sich nicht laden.');
  return { mappe, glb: modell.rumpf };
}

/**
 * A1578: Scheitert der Wechsel, bevor hier je ein Modell gelesen war, gilt die Mappe des Graphen: Ein
 * spätes erstes Lesen darf dann keine andere darüberlegen. `null`: jede. Der Name steht im Satz, erkannt
 * wird sie am Platz (A1584).
 */
let nurNochMappe: string | null = null;

/** Die schon geholte Mappe für das nächste `ladeMappe` (A1511): dann wird ohne Warten gelegt. */
let vorgeholt: GeholteMappe | undefined;

/** Das jüngste `ladeMappe`. Nur seine Antworten gelten. */
let juengstes = 0;

/**
 * Holt die Mappe und legt das Modell an. Gibt den Satz zurück, der dem Menschen sagt, was ist.
 *
 * A1560: `null`, wenn inzwischen ein jüngeres Lesen begonnen hat. Kam das Modell der ersten Mappe
 * langsamer als «Datei laden …», legte sich die alte Mappe über die neue: Der Knoten zeigte wieder sie,
 * und der Satz, wo die bisherigen Bilder sind, war weg.
 */
export async function ladeMappe(): Promise<string | null> {
  const dieses = ++juengstes;
  const geholt = vorgeholt;
  vorgeholt = undefined;
  let mappe: MappeAntwort;
  if (geholt) {
    mappe = geholt.mappe;
  } else {
    // Die Mappe, die auf der Visbox-Seite offen war (`?ordner=`), sonst die vom Serverstart.
    let antwort: Response;
    try {
      antwort = await fetch(`./mappe${location.search}`);
    } catch {
      return SATZ_MAPPE_NICHT_LESBAR;
    }
    if (dieses !== juengstes) return null;
    if (!antwort.ok) return satzZurMappenAntwort(antwort);
    mappe = (await antwort.json()) as MappeAntwort;
    if (dieses !== juengstes) return null;
  }
  if (nurNochMappe) {
    const bleibt = nurNochMappe;
    const name = mappe.mappe ?? mappe.name;
    const dieselbe = name === bleibt && (!mappe.ort || (await gehoertZumGraph(mappe.ort).catch(() => false)));
    if (dieses !== juengstes) return null;
    if (!dieselbe) {
      return `Hier bleibt «${bleibt}» offen, das Modell einer anderen Mappe${name === bleibt ? ' gleichen Namens' : ''} wird nicht gezeigt.`;
    }
  }
  offeneMappe = mappe.mappe ?? mappe.name ?? null;
  offeneAntwort = mappe;
  raeumeGelegtes();
  // F1 (Entscheid 109 A): «geladen» erst, wenn die glb bereitliegt — das 3D-Fenster im
  // Modell-Knoten holt sie mit `exportGlb`, sobald der Zustand umspringt.
  const zustand = zustandAusMappe(mappe);
  // Entscheid 92 (Blatt 23): die Auto-Kamera zeigt, was der Heim-PC rechnen wird — vor dem
  // Hochzaehlen der Revision unten, damit der Knoten gleich in seiner Hoehe steht.
  // A0270: der Varianten-Knoten nennt bei einer nachgezogenen Mappe den Weg zu Standpunkten (vor
  // `registriereHeimStandpunkte`, das die Hörer ruft).
  registriereStandpunkteNachgezogen(mappe.glb && mappe.auskunft_nachgezogen === true);
  registriereHeimStandpunkte(mappe.glb && mappe.standpunkte ? mappe.standpunkte : null);
  // L4-4: eine andere Mappe hat andere Blicke.
  registriereBlickQuelle({ blicke: blickeAusMappe(mappe.blicke), leerSatz: KEIN_MAPPEN_BLICK_SATZ });
  // Entscheide 95/95a: eine andere Mappe hat andere Skizzen — der Knoten liest sie neu.
  void aktualisiereSkizzen();
  if (!mappe.glb) {
    legeModell(mappe, null);
    setzeModellLadeZustand(zustand);
    useProject.setState((s) => ({ revision: s.revision + 1 }));
    return mappe.grund || 'Die Mappe hat noch kein Modell.';
  }

  const modell = geholt ? null : await fetch(
    // A1584: das Modell genau dieser Mappe, auch wenn die Adresse inzwischen eine andere nennt.
    `./modell.glb${mappe.ort ? `?ort=${encodeURIComponent(mappe.ort)}` : location.search}`,
  );
  const glb = !modell ? geholt!.glb : modell.ok ? await modell.arrayBuffer() : null;
  if (!geholt && dieses !== juengstes) return null;
  if (modell && !glb) {
    // Die glb der vorigen Mappe gilt nicht mehr: das 3D-Fenster sagt «Modell nicht lesbar».
    legeModell(mappe, null);
    setzeModellLadeZustand(zustand);
    return 'Das Modell der Mappe liess sich nicht laden.';
  }
  legeModell(mappe, glb);

  if (!mappe.huellbox_m) {
    setzeModellLadeZustand(zustand);
    return `Modell «${mappe.name ?? 'ohne Namen'}» geladen, aber ohne Umriss: ${mappe.grund}`;
  }
  const { doc } = useProject.getState();
  const geschoss: Storey = {
    id: newId('st'),
    kind: 'storey',
    name: 'Mappe',
    index: 0,
    elevation: 0,
    height: Math.max(1, Math.round((mappe.huellbox_m[1][2] - mappe.huellbox_m[0][2]) * 1000)),
    cutHeight: 1100,
  };
  const huelle: FreeMesh = {
    id: newId('fm'),
    kind: 'freemesh',
    storeyId: geschoss.id,
    name: `Hüllbox des Modells aus der Mappe «${mappe.name ?? ''}»`,
    ...huellboxAlsNetz(mappe.huellbox_m),
  };
  doc.apply([
    { id: geschoss.id, before: null, after: geschoss },
    { id: huelle.id, before: null, after: huelle },
  ]);
  gelegt = { geschoss, huelle };
  setzeModellLadeZustand(zustand);
  useProject.setState((s) => ({ revision: s.revision + 1, activeStoreyId: geschoss.id }));
  return `Modell «${mappe.name ?? 'ohne Namen'}» aus der Mappe geladen.`;
}

/** Wie oft nachgefragt wird, solange eine Datei geladen wird. */
export const NACHFRAGE_MS = 800;
/** A1511: So lange darf eine Nachfrage dauern; fünf hintereinander ohne Antwort ergeben den Satz (unter 25 s). */
export const NACHFRAGE_FRIST_MS = 4000;
/** Wie lange höchstens: eine grosse IFC braucht Minuten (Umwandlung und Raumleser haben am
 *  Heim-PC je eigene Fristen); danach sagt der Knoten, dass der Heim-PC nicht mehr meldet. */
export const NACHFRAGE_HOECHSTENS_MS = 30 * 60 * 1000;

async function fehlerSatz(antwort: Response): Promise<string> {
  const text = await antwort.text();
  try {
    return (JSON.parse(text) as { fehler?: string }).fehler ?? text;
  } catch {
    return text || `Der Heim-PC antwortet mit ${antwort.status}.`;
  }
}

/** Ein Satz für «läuft», mit der Zeit seit Beginn. */
export function laeuftSatz(stand: Pick<LadeStand, 'satz' | 'seit_s'>): string {
  const s = Math.max(0, Math.round(stand.seit_s));
  const zeit = s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s`;
  return `${stand.satz} (${zeit})`;
}

/** Die Antwort, oder nach der Frist der Satz: Eine Nachfrage ohne Ende hielte das Laden für immer fest. */
async function mitFrist<T>(antwort: Promise<T>, ms: number): Promise<T> {
  let uhr: ReturnType<typeof setTimeout> | undefined;
  const zuLang = new Promise<never>((_, wirf) => {
    uhr = setTimeout(() => wirf(new Error('Der Heim-PC antwortet nicht.')), ms);
  });
  try {
    return await Promise.race([antwort, zuLang]);
  } finally {
    clearTimeout(uhr);
  }
}

const warte = (ms: number) => new Promise((fertig) => setTimeout(fertig, ms));

/** Wie lange der Satz unten steht: bis er geschlossen wird (grösste Frist für `setTimeout`). */
const BLEIBT_STEHEN_MS = 2 ** 31 - 1;
/** Der Satz, der zuletzt unten gezeigt wurde. */
let satzUnten: string | null = null;
/** Alte Sätze, deren Karte gerade unter neueren Meldungen verdeckt und so noch nicht zu schliessen ist. */
let zuSchliessen: string[] = [];
let schliesser: ReturnType<typeof setInterval> | undefined;

/** Schliesst die Karten der alten Sätze über ihren ✕-Knopf (wie `graph-sichern.ts`, von aussen geht es nur so). */
function schliesseAlte(sofort = false): void {
  // Beim Öffnen kann ein Satz überholt sein, bevor die Ansicht gezeichnet ist (M4).
  if (document.getElementById('root')?.childElementCount === 0) return;
  const verdeckt = document.querySelector('[data-testid="meldung-stapel-hinweis"]') !== null;
  zuSchliessen = zuSchliessen.filter((satz) => {
    const karten = Array.from(document.querySelectorAll('[data-testid="meldung-fehler"], [data-testid="meldung-info"]')).filter(
      (karte) => karte.querySelector('.k-meldung-text')?.textContent === satz,
    );
    // Trägt der neue Fehlschlag denselben Satz, bleibt seine Karte (die unterste) stehen.
    if (karten.length > (satz === satzUnten ? 1 : 0)) {
      karten[0]?.querySelector<HTMLButtonElement>('.k-meldung-schliessen')?.click();
      return false;
    }
    return verdeckt || sofort; // eben erst gezeigt, ist die Karte noch nicht da: gleich noch einmal
  });
  if (zuSchliessen.length === 0) {
    clearInterval(schliesser);
    schliesser = undefined;
  }
}

/** Ein neuer Ladeversuch beginnt: der Satz des letzten verschwindet. */
function raeumeSatzUnten(): void {
  if (satzUnten === null || typeof document === 'undefined') return;
  zuSchliessen.push(satzUnten);
  satzUnten = null;
  schliesser ??= setInterval(() => schliesseAlte(), 500);
  schliesseAlte(true);
}

/**
 * A1560: Der Satz beim Öffnen gehört zur Mappe von vorher. Ein Ladeversuch räumt ihn weg wie jeden
 * alten Satz, sonst steht er noch über dem, der sagt, wo die bisherigen Bilder sind. Steht schon ein
 * Satz zum Laden da, gilt dieser.
 */
export function zeigeOeffnen(satz: string | null): void {
  if (satz === null || satzUnten !== null) return;
  satzUnten = satz;
  meldeUnten(satz);
}

/**
 * A1292: Der Knoten kürzt den Fehlersatz auf vier Zeilen, der nächste Schritt fiel weg. Ein
 * gescheitertes Laden steht darum zusätzlich ganz als Meldung unten, bis sie geschlossen wird oder
 * ein neuer Versuch beginnt.
 *
 * A1423: Ebenso, wenn das Modell jetzt in einer anderen Mappe liegt als der offenen. Die Knotenansicht
 * öffnet so klein, dass den Satz im Knoten niemand liest.
 */
async function mitSatzUnten<Z extends ModellLadeZustand | null>(laden: (zeige: (satz: string, ton?: 'info' | 'fehler') => void) => Promise<Z>): Promise<Z> {
  const zeige = (satz: string, ton: 'info' | 'fehler' = 'fehler', nochmals?: () => void) => {
    if (satz === satzUnten) return; // `verfolge` hat ihn in diesem Versuch schon gezeigt
    if (satzUnten !== null) raeumeSatzUnten();
    satzUnten = satz;
    meldeUnten(satz, {
      ton,
      dauerMs: BLEIBT_STEHEN_MS,
      ...(nochmals ? { aktion: { label: 'Nochmals versuchen', run: nochmals, testid: 'modell-nochmals-unten' } } : {}),
    });
  };
  raeumeSatzUnten();
  try {
    const ende = await laden(zeige);
    // Eine Rückfrage (A1339) ist kein Fehlschlag: Sie steht mit ihren Knöpfen im Knoten.
    if (ende?.stand === 'fehler' && !ende.frage) zeige(ende.satz, 'fehler', ende.nochmals);
    if (ende?.stand === 'geladen' && ende.vorher && ende.satz) zeige(ende.satz, 'info');
    if (satzUnten?.endsWith(SATZ_NICHTS_EINTIPPEN)) raeumeSatzUnten(); // kein anderer Satz hat ihn abgelöst
    return ende;
  } catch (fehler) {
    zeige(fehler instanceof Error ? fehler.message : String(fehler)); // derselbe Satz wie im Knoten
    throw fehler;
  }
}

/**
 * Die Lade-Fähigkeit für den Modell-Knoten (Entscheid 90). `formate`/`annehmen` kommen vom
 * Server (`GET ./modell-laden`, also aus `importeur.WEGE`) — bis die Antwort da ist, stehen
 * sie leer bzw. auf der Liste, die der Server zuletzt hatte.
 */
export function ladeWirt(sicht?: Pick<LadeSicht, 'formate' | 'annehmen'>): ModellLadeWirt {
  return {
    formate: sicht?.formate ?? [],
    annehmen: sicht?.annehmen ?? '',
    laden: (datei, melde) => mitSatzUnten(async () => {
      const formular = new FormData();
      formular.append('datei', datei, datei.name);
      // A1423: mit der Mappe, die HIER offen ist. Am Heim-PC kann inzwischen ein anderes Gerät eine
      // andere geöffnet haben.
      if (offeneMappe) formular.append('mappe', offeneMappe);
      if (offeneAntwort?.ort) formular.append('ort', offeneAntwort.ort);
      const antwort = await fetch('./modell-laden', { method: 'POST', body: formular });
      if (!antwort.ok) return { stand: 'fehler', datei: datei.name, satz: await fehlerSatz(antwort) };
      const begonnen = ((await antwort.json()) as LadeSicht).laden;
      if (!begonnen) return { stand: 'fehler', datei: datei.name, satz: 'Der Heim-PC hat das Laden nicht begonnen.' };
      return verfolge(begonnen, melde, !offeneMappe); // sonst fragt der Heim-PC vor einem Wechsel
    }),
    // A1339: Nur die Kennung der gezeigten Frage macht aus einem Klick eine Antwort. Kommt keine
    // Antwort zurück, bleibt die Frage stehen; der Heim-PC nimmt jede Kennung nur einmal an.
    antworten: (frage, wahl, melde) => mitSatzUnten(async () => {
      let antwort: Response;
      try {
        antwort = await fetch(`./modell-laden?kennung=${encodeURIComponent(frage.kennung)}&antwort=${wahl}`, { method: 'POST' });
      } catch {
        return { stand: 'fehler', datei: frage.datei, satz: 'Der Heim-PC antwortet nicht.', frage };
      }
      if (!antwort.ok) return { stand: 'fehler', datei: frage.datei, satz: await fehlerSatz(antwort) };
      const begonnen = ((await antwort.json()) as LadeSicht).laden;
      if (begonnen) return verfolge(begonnen, melde, wahl !== 'neue_fassung');
      // «Nichts ändern»: zurück zum Modell der Mappe, auch wenn sie erst nach der Wahl fertig geladen war.
      return offeneAntwort ? zustandAusMappe(offeneAntwort) : null;
    }),
    // A1481: Die Mac-App reicht nur `/knoten` und `/bruecke` weiter, dort bleibt es beim Satz. Eine Mappe
    // am Mac bringt ihn nicht mit (`mappenpaket.paket`).
    ...(imEigenenSchema() ? {} : { achseWaehlen: waehleAchse }),
  };
}

/**
 * A1481: Die Wahl geht an dieselbe Stelle wie auf der Web-Seite, danach gilt, was die Mappe sagt. A1617: Sie
 * nennt das Modell, das hier zu sehen ist, und legt es danach neu an (Hüllbox, Standpunkte, Vorschau).
 */
async function waehleAchse(frage: HochachseFrage, achse: string): Promise<ModellLadeZustand> {
  const ort = offeneAntwort?.ort ?? '';
  const rufe = async (weg: string, wie?: RequestInit): Promise<Response> => {
    let antwort: Response;
    try {
      antwort = await fetch(weg, wie);
    } catch {
      throw new Error('Der Heim-PC antwortet nicht.');
    }
    // Hat inzwischen ein anderes Fenster gewählt, steht hier noch die Frage von vorher.
    if (antwort.status === 409) throw new Error(`${await fehlerSatz(antwort)} Lade die Knotenansicht neu.`);
    if (!antwort.ok) throw new Error(await fehlerSatz(antwort));
    return antwort;
  };
  await rufe('../api/einstellungen', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      ort,
      einstellungen: { up_axis: achse },
      gesehen: { up_axis: frage.angabe },
      modell: offeneAntwort?.glb_abdruck ?? null,
    }),
  });
  let mappe: MappeAntwort;
  let modell: ArrayBuffer | null;
  try {
    mappe = (await (await rufe(`./mappe?ort=${encodeURIComponent(ort)}`)).json()) as MappeAntwort;
    modell = mappe.glb ? await (await rufe(`./modell.glb?ort=${encodeURIComponent(ort)}`)).arrayBuffer() : null;
  } catch {
    throw new Error(`Gespeichert: ${achse} oben. Die Ansicht liess sich danach nicht erneuern. Lade sie neu.`);
  }
  if (offeneAntwort?.ort === ort && achsenDerMappe(offeneAntwort).jetzt === achsenDerMappe(mappe).jetzt) {
    offeneAntwort = mappe; // «behalten»: Das Modell bleibt gelegt, sonst gälte die Grundlage als alt.
  } else if (offeneAntwort?.ort === ort) {
    // Die Standpunkte der vorigen Achse gelten nicht mehr.
    registriereStandpunkteAbfrage(standpunkteAbfrageDerMappe());
    vorgeholt = { mappe, glb: modell };
    await ladeMappe();
  }
  return zustandAusMappe(mappe);
}

const SATZ_VORHER_UNGELESEN =
  'Der Graph der bisherigen Mappe liess sich hier nicht lesen. Er ist unverändert; was du seither gemacht hast, ist nicht gesichert.';

/** A1494: Beim Wechsel in eine andere Mappe geht verloren, was in der letzten Sekunde davor getippt wurde. */
export const SATZ_NICHTS_EINTIPPEN = 'Bitte jetzt nichts eintippen, die Ansicht wechselt gleich.';

/**
 * Fragt nach, bis das Laden nicht mehr läuft, und lädt dann die (neue) Mappe. `wechselt: false` heisst,
 * das Modell kommt sicher in die offene Mappe (A1494).
 */
export async function verfolge(
  stand: LadeStand,
  melde: (z: ModellLadeZustand) => void,
  wechselt = true,
): Promise<ModellLadeZustand> {
  return mitSatzUnten(async (zeige) => {
    // Im Knoten liest es in der kleinen Ansicht niemand, darum steht es auch unten.
    const warne = (l: LadeStand): void => {
      melde({ stand: 'laeuft', datei: l.datei, satz: `${SATZ_NICHTS_EINTIPPEN} ${l.stand === 'laeuft' ? laeuftSatz(l) : 'Das Modell wird geholt.'}` });
      zeige(`«${l.datei}» wird geladen. ${SATZ_NICHTS_EINTIPPEN}`, 'info');
    };
    const ende = Date.now() + NACHFRAGE_HOECHSTENS_MS;
    let jetzt: LadeStand = stand;
    let rueckfrage: LadeSicht['rueckfrage'] = null;
    let fehlversuche = 0;
    while (jetzt.stand === 'laeuft') {
      if (wechselt && !jetzt.am_mac && !jetzt.nur_am_heim_pc) warne(jetzt);
      else melde({ stand: 'laeuft', datei: jetzt.datei, satz: laeuftSatz(jetzt) });
      if (Date.now() > ende) {
        return { stand: 'fehler', datei: jetzt.datei, satz: 'Der Heim-PC meldet seit einer halben Stunde nichts Neues. Die Visbox-Seite zeigt, ob die Mappe angekommen ist.' };
      }
      await warte(NACHFRAGE_MS);
      try {
        const antwort = await mitFrist(fetch('./modell-laden'), NACHFRAGE_FRIST_MS);
        if (!antwort.ok) throw new Error(await fehlerSatz(antwort));
        const sicht = (await antwort.json()) as LadeSicht;
        const neu = sicht.laden;
        rueckfrage = sicht.rueckfrage;
        if (!neu || neu.kennung !== stand.kennung) {
          return { stand: 'fehler', datei: stand.datei, satz: 'Der Heim-PC weiss von diesem Laden nichts mehr — vermutlich wurde er neu gestartet.' };
        }
        jetzt = neu;
        fehlversuche = 0;
      } catch (fehler) {
        fehlversuche += 1;
        if (fehlversuche >= 5) {
          // A1584: Am Heim-PC lädt es vielleicht fertig. Der neue Versuch fragt weiter nach.
          if (wechselt && !jetzt.am_mac) nichtGelesen = true;
          return { stand: 'fehler', datei: stand.datei, satz: `Der Heim-PC antwortet nicht: ${String(fehler)}`, nochmals: () => void versucheNochmals(jetzt, wechselt) };
        }
      }
    }
    if (jetzt.stand === 'fehler') {
      if (!rueckfrage || rueckfrage.kennung !== (jetzt.frage ?? jetzt.frage_mappe)) return { stand: 'fehler', datei: jetzt.datei, satz: jetzt.satz };
      const { neue_mappe: neueMappe, kennung, datei, mappe, fassung, vorhanden } = rueckfrage;
      const andereMappe = rueckfrage.art === 'andere_mappe';
      // Der Satz des Heim-PC schickt auf die Web-Seite; hier stehen die Knöpfe selbst.
      const satz = andereMappe
        ? `Nichts geändert. In welche Mappe soll «${datei}»?`
        : `Nichts geändert. «${datei}» gibt es hier schon, mit anderem Inhalt.`;
      const frage = { kennung, datei, mappe, fassung, neueMappe, ...(andereMappe ? { andereMappe } : {}), ...(vorhanden ? { vorhanden } : {}) };
      return { stand: 'fehler', datei: jetzt.datei, satz, frage };
    }
    // A1339: Die neue Mappe gehört nicht in die offene am Mac. Dort bleibt, was da ist.
    if (jetzt.nur_am_heim_pc) {
      const bleibt = offeneAntwort ? zustandAusMappe(offeneAntwort) : ({ stand: 'leer' } as const);
      return { ...bleibt, satz: jetzt.satz };
    }

    // SCHRITT 3 (21.10.2026): IN DER MAC-APP MIT MAPPE AM MAC kommt das Modell in DIESE Mappe —
    // die App holt es von der neuen Mappe am Heim-PC (`holeInDieMappeAmMac`).
    // BEFUND «ANDERE DATEI» (Mac 0.3.67, 25.10.2026): Sagt der Heim-PC, dass das Laden aus einer Mappe
    // am Mac kam (`am_mac`), MUSS die App es übernehmen — ein 404 ist dann kein «nichts zu tun».
    const amMac = Boolean(jetzt.am_mac) && imEigenenSchema();
    const nichtGeholt = await holeInDieMappeAmMac(jetzt.mappe, undefined, undefined, amMac);
    if (nichtGeholt) return { stand: 'fehler', datei: jetzt.datei, satz: nichtGeholt };

    // GELADEN: Die neue Mappe ist am Server jetzt die zuletzt geoeffnete. Ein `?ordner=` in der
    // Adresse zeigte weiter auf die alte — er faellt weg, dann laedt `ladeMappe` die neue.
    const vorher = offeneMappe;
    const vorherOrt = offeneAntwort?.ort;
    // A1511: «lesbar» heisst, die Ansicht hat eine Mappe gelesen, in die gesichert werden kann.
    const hatte = offeneAntwort !== null && Boolean(vorher);
    // A1578: Zu bewahren ist auch ein Graph, dessen Modell noch nicht oder nie gelesen wurde.
    const bewahren = hatte || (!amMac && graphHatMappe());
    if (bewahren && offeneAntwort === null) nurNochMappe = graphMappe();
    const ungelesen = !amMac && Boolean(jetzt.vorher) && graphUngelesen();
    if (!amMac && (jetzt.vorher || !vorher)) warne(jetzt);
    // A1511: eine andere Mappe ist auch eine gleichnamige an einem anderen Ort.
    const andererOrt = (m: MappeAntwort | null) => Boolean(m?.ort && vorherOrt && m.ort !== vorherOrt);
    // A1511: ZUERST ALLES HOLEN UND SICHERN, DANN TAUSCHEN. Scheitert etwas davor, ändert sich nichts:
    // Name, Modell und Graph bleiben von der bisherigen Mappe.
    let geholt: GeholteMappe | undefined;
    let graph: NeuerGraph | undefined;
    if (!amMac) {
      try {
        geholt = await holeMappe(jetzt.ort);
        const andere = (geholt.mappe.mappe ?? geholt.mappe.name ?? null) !== vorher || andererOrt(geholt.mappe);
        if (beiAndererMappe && andere) {
          graph = await holeNeuenGraph(fetch, geholt.mappe.ort, AbortSignal.timeout(WECHSEL_HOECHSTENS_MS));
          if (bewahren) await sichereVorDemWechsel();
        }
      } catch (fehler) {
        if (bewahren) return bleibtOffen(jetzt, fehler, wechselt);
        geholt = undefined; // Es gibt nichts zu bewahren: weiter wie beim Öffnen.
        graph = undefined;
      }
    }
    if (location.search) history.replaceState(null, '', location.pathname);
    nurNochMappe = null;
    vorgeholt = geholt;
    merkeNeuenGraph(graph, !bewahren);
    const zuvor = offeneAntwort;
    await ladeMappe();
    // Generalprobe 327 (S2): eine ANDERE Mappe bringt ihren Graph mit (oder den fertigen Anfang) —
    // eine neue Fassung in derselben Mappe behält den Graph, an dem gerade gearbeitet wird.
    if (offeneMappe !== vorher && beiAndererMappe) await beiAndererMappe();
    // Gleicher Name an anderem Ort (A1511).
    else if (andererOrt(offeneAntwort) && beiAndererMappe) await beiAndererMappe();
    else merkeNeuenGraph(undefined);
    // A1584: `ladeMappe` sagt einen Fehler nur als Satz. Ist nichts gelesen, ist auch nicht gewechselt.
    if (!amMac && !geholt && offeneAntwort === zuvor) return bleibtOffen(jetzt, new Error(SATZ_MAPPE_NICHT_LESBAR), wechselt);
    nichtGelesen = false;
    // MIT MAPPE AM MAC zeigt der Knoten, was IN DER MAPPE AM MAC liegt — nicht die Zahl des Heim-PC.
    // Bis 0.3.67 stand hier «38 Bauteile» vom Heim-PC, die Mappe am Mac hatte weiter 30.
    if (amMac) return zustandNachDemHolen(jetzt, offeneAntwort);
    return {
      stand: 'geladen',
      bauteile: jetzt.bauteile ?? null,
      herkunft: jetzt.herkunft ?? 'glb',
      mappe: jetzt.mappe ?? '',
      ...(jetzt.fassung ? { fassung: jetzt.fassung } : {}),
      satz: ungelesen ? `${jetzt.satz} ${SATZ_VORHER_UNGELESEN}` : jetzt.satz,
      ...(jetzt.vorher ? { vorher: jetzt.vorher } : {}),
      ...(offeneAntwort?.oben ? { oben: offeneAntwort.oben } : {}),
    };
  });
}

/** A1584: «Nochmals versuchen» liest die neue Mappe noch einmal und wechselt, wenn alles da ist. */
async function versucheNochmals(jetzt: LadeStand, wechselt: boolean): Promise<void> {
  const { zustand } = modellLadeStand();
  if (zustand.stand === 'laeuft') return; // ein zweiter Klick, oder es lädt schon eine andere Datei
  const vorher = geltendesModell(zustand);
  setzeModellLadeZustand({ stand: 'laeuft', datei: jetzt.datei, satz: `«${jetzt.datei}» wird noch einmal geholt …` });
  let ende: ModellLadeZustand;
  try {
    ende = await verfolge(jetzt, setzeModellLadeZustand, wechselt);
  } catch (fehler) {
    ende = { stand: 'fehler', datei: jetzt.datei, satz: fehler instanceof Error ? fehler.message : String(fehler) };
  }
  setzeModellLadeZustand(ende.stand === 'fehler' && vorher && !ende.noch ? { ...ende, noch: vorher } : ende);
}

/**
 * A1511: Die Ansicht kann nicht in die neue Mappe. Dann bleibt die bisherige ganz offen (auch am
 * Modell-Knoten, H5), und der Satz sagt, wo die Datei liegt. A1584: «Nochmals versuchen» führt dorthin.
 */
function bleibtOffen(jetzt: LadeStand, fehler: unknown, wechselt: boolean): ModellLadeZustand {
  const bisher = offeneAntwort ? zustandAusMappe(offeneAntwort) : null;
  const roh = fehler instanceof Error ? fehler.message : String(fehler);
  const grund = fehler instanceof TypeError || (fehler as { name?: unknown } | null)?.name === 'TimeoutError'
    ? 'Der Heim-PC antwortet nicht.'
    : (satzFuerMenschen(roh) ?? 'Der Heim-PC antwortet nicht.');
  // Am Heim-PC ist vielleicht schon die neue die zuletzt geöffnete: Skizzen, Standpunkte und ein
  // Neuladen sollen trotzdem die hier offene meinen.
  if (offeneAntwort?.ort) history.replaceState(null, '', `${location.pathname}?ort=${encodeURIComponent(offeneAntwort.ort)}`);
  // B1: eine neue Fassung in der offenen Mappe. Es gibt keine «neue», nur das Modell ist noch das alte.
  const bleibt = offeneMappe ?? graphMappe() ?? '';
  const dieselbe = !jetzt.vorher && jetzt.mappe === bleibt;
  nichtGelesen = true;
  const hier = bleibt ? `Hier bleibt «${bleibt}» offen` : 'Hier ist noch keine Mappe gelesen';
  return {
    stand: 'fehler',
    datei: jetzt.datei,
    nochmals: () => void versucheNochmals(jetzt, wechselt),
    satz: dieselbe
      ? `«${jetzt.datei}» ist in der Mappe «${jetzt.mappe ?? ''}» angekommen, hier steht noch das alte Modell: ${grund}`
      : `Die neue Mappe «${jetzt.mappe ?? ''}» ist angelegt, hier aber noch nicht gelesen. ${hier}: ${grund}`,
    ...(bisher?.stand === 'geladen'
      ? { noch: { bauteile: bisher.bauteile, herkunft: bisher.herkunft, mappe: bisher.mappe, ...(bisher.fassung ? { fassung: bisher.fassung } : {}) } }
      : {}),
  };
}

/** Der Weg der Mac-App nach «Datei laden …» (`Mappenkern.wegModellHolen`) — nur dort bekannt. */
export const WEG_MODELL_HOLEN = './mappe-holen';

/**
 * «Visbox eigenständig», Schritt 3 (21.10.2026, Blatt 36): Die Mappe liegt am Mac. «Datei laden …»
 * wandelt die Datei weiter am Heim-PC (IfcOpenShell liegt dort, hinter der Prozessgrenze) und legt
 * dort eine Mappe an; danach holt die App deren Modell **in die offene Mappe am Mac**. Gibt `null`
 * zurück, wenn alles da ist oder nichts zu tun war (nicht in der App, oder keine Mappe am Mac
 * offen: dann antwortet die App 404 und es bleibt wie bis 0.3.14), sonst den Satz der App.
 */
export async function holeInDieMappeAmMac(
  mappe: string | null | undefined,
  holen: typeof fetch = (e, i) => fetch(e, i),
  protokoll: string = location.protocol,
  /** Befund «Andere Datei» (0.3.67): Das Laden kam aus einer Mappe am Mac (`LadeStand.am_mac`) —
   *  dann ist ein 404 kein «nichts zu tun», sondern ein Modell, das nicht ankam. */
  mussAmMac = false,
): Promise<string | null> {
  if (!imEigenenSchema(protokoll)) return null;
  if (!mappe) return mussAmMac ? SATZ_NICHT_IN_DER_MAPPE_AM_MAC : null;
  const antwort = await holen(WEG_MODELL_HOLEN, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mappe }),
  });
  if (antwort.ok) return null;
  if (antwort.status === 404 && !mussAmMac) return null;
  const satz = await fehlerSatz(antwort);
  return antwort.status === 404 ? `${SATZ_NICHT_IN_DER_MAPPE_AM_MAC} (${satz})` : satz;
}

/** Der Satz, wenn der Heim-PC fertig ist, die Mappe am Mac das Modell aber nicht übernommen hat. */
export const SATZ_NICHT_IN_DER_MAPPE_AM_MAC =
  'Am Heim-PC ist das Modell umgewandelt, aber die Mappe am Mac hat es nicht übernommen — bitte «Andere Datei …» noch einmal.';

/**
 * Befund «Andere Datei» (Mac 0.3.67, 25.10.2026): der Zustand des Modell-Knotens nach dem Holen in die
 * Mappe am Mac — aus der Mappe am Mac (`./mappe`, frisch gelesen), nicht aus dem Stand des Heim-PC. Hat
 * die Mappe am Mac danach nicht den Zwilling und die Fassung, die der Heim-PC eben gemeldet hat, ist das
 * ein Fehler mit Satz und dem Modell, das weiter gilt — vorher stand «38 Bauteile», und beim nächsten
 * Öffnen waren es wieder 30.
 */
export function zustandNachDemHolen(jetzt: LadeStand, amMac: MappeAntwort | null): ModellLadeZustand {
  const bauteileMac = amMac?.bauteile ?? null;
  const uebernommen =
    amMac !== null &&
    amMac.glb &&
    // `heim_mappe` fehlt nur bei einer App vor diesem Bau — dann tragen Fassung und Bauteile den Vergleich.
    (!jetzt.mappe || amMac.heim_mappe === undefined || amMac.heim_mappe === jetzt.mappe) &&
    (jetzt.fassung == null || amMac.fassung == null || amMac.fassung === jetzt.fassung) &&
    (jetzt.bauteile == null || bauteileMac === jetzt.bauteile);
  if (!uebernommen) {
    const zahlen =
      jetzt.bauteile != null && bauteileMac != null
        ? ` Am Heim-PC ${jetzt.bauteile} Bauteile, in der Mappe am Mac weiter ${bauteileMac}.`
        : '';
    return {
      stand: 'fehler',
      datei: jetzt.datei,
      satz: SATZ_NICHT_IN_DER_MAPPE_AM_MAC + zahlen,
      ...(amMac?.glb
        ? {
            noch: {
              bauteile: bauteileMac,
              herkunft: amMac.herkunft ?? 'glb',
              mappe: amMac.mappe ?? amMac.name ?? '',
              ...(amMac.fassung ? { fassung: amMac.fassung } : {}),
            },
          }
        : {}),
    };
  }
  return { ...(zustandAusMappe(amMac!) as Extract<ModellLadeZustand, { stand: 'geladen' }>), satz: jetzt.satz };
}

/**
 * Befund «Andere Datei» (Mac 0.3.67): Ein Laden aus DIESER Mappe am Mac ist am Heim-PC fertig, aber die
 * Mappe am Mac hat es nicht (die Seite wurde während der Umwandlung neu geladen, oder ein früherer Bau
 * hat das Holen still übersprungen). Beim Öffnen holt die Seite es nach — einmal, nur wenn der Stand
 * des Heim-PC die Mappe am Mac nennt und Zwilling, Fassung oder Bauteile abweichen. Gibt den Zustand
 * für den Knoten zurück, oder `null`, wenn nichts zu tun war.
 */
export async function nimmFertigesLadenAn(
  laden: LadeStand | null | undefined,
  holen: typeof fetch = (e, i) => fetch(e, i),
  protokoll: string = location.protocol,
): Promise<ModellLadeZustand | null> {
  const amMac = offeneAntwort;
  if (!laden || laden.stand !== 'geladen' || !laden.am_mac || !laden.mappe) return null;
  if (!imEigenenSchema(protokoll) || !amMac?.am_mac) return null;
  if (laden.am_mac !== (amMac.mappe ?? amMac.name)) return null;
  if (zustandNachDemHolen(laden, amMac).stand === 'geladen') return null;
  const nichtGeholt = await holeInDieMappeAmMac(laden.mappe, holen, protokoll, true);
  if (nichtGeholt) return { stand: 'fehler', datei: laden.datei, satz: nichtGeholt };
  await ladeMappe();
  return zustandNachDemHolen(laden, offeneAntwort);
}

/** Die Anfrage an den Server für die Mappe dieser Seite, mit `name` dazu (`?ordner=` bleibt). */
function mappenFrage(zusatz: Record<string, string> = {}): string {
  const frage = new URLSearchParams(location.search);
  for (const [k, v] of Object.entries(zusatz)) frage.set(k, v);
  const text = frage.toString();
  return text ? `?${text}` : '';
}

/**
 * Die Skizzen-Quelle für den Knoten «Skizze vom iPad» (Entscheide 95/95a). Liest die Adresse der
 * Seite bei jedem Ruf neu: Nach dem Laden einer Datei fällt `?ordner=` weg (`verfolge`), dann
 * gilt die zuletzt geöffnete Mappe.
 */
export function skizzenQuelleDerMappe(): SkizzenQuelle {
  // A1485: der Stand jeder Skizze, aus dem Inhalt ihrer Datei. Er steht in der Adresse des Bildes, darum
  // zeigt der Knoten nach einem Austausch unter gleichem Namen das neue. Eine Mappe am Mac nennt keinen.
  let staende = new Map<string, string>();
  return {
    async liste() {
      const antwort = await fetch(`./mappe${mappenFrage()}`);
      if (!antwort.ok) throw new Error(await fehlerSatz(antwort));
      const mappe = (await antwort.json()) as MappeAntwort;
      const liste = Array.isArray(mappe.skizzen) ? mappe.skizzen.filter((s) => typeof s?.name === 'string' && s.name) : [];
      staende = new Map(liste.flatMap((s) => (s.bildstand ? [[s.name, s.bildstand] as const] : [])));
      return liste;
    },
    bildUrl: (name) => {
      const stand = staende.get(name);
      return `./skizze${mappenFrage(stand ? { name, stand } : { name })}`;
    },
  };
}

/** Ein Bild eines Auftrags in der Mappe am Mac (`Mappenkern.auftragsweg`): `bilder/<auftrag>/<name>.png`. */
const UNTERLAGE_AUS_AUFTRAG = /^bilder\/(vis-[0-9]+-[0-9a-f]{6})\/([^/]+\.png)$/;

/**
 * DIE SKIZZE REIST MIT (Demobefund 25.10.2026, Mac 0.3.66): In einer Mappe AM MAC hat der Heim-PC
 * die Skizzen vom iPad nicht — «Bild aus Skizze» kam mit «liegt nur am Mac» zurück. Diese Quelle
 * (angemeldet in `main.tsx`, `registriereSkizzenAnlage`) legt der Bestellung dann die Skizze bei: ihr
 * Bild (`./skizze?name=…`, aus der Mappe am Mac), die Unterlage, auf die gezeichnet wurde (ein Bild
 * eines Auftrags: `./bruecke/jobs/<auftrag>/artifacts/<name>`, aus der Mappe oder vom Heim-PC), die
 * Bemerkung. Ohne Mappe am Mac (`am_mac` fehlt) `null`: Dann hat der Heim-PC die Skizze selbst.
 * Der Heim-PC prüft alles noch einmal (PNG, Grösse, Name in der Mappe) — geglaubt wird hier nichts.
 */
export function skizzenAnlageDerMappe(holen: typeof fetch = (e, i) => fetch(e, i)): (name: string) => Promise<SkizzenAnlage | null> {
  return async (name) => {
    const antwort = await holen(`./mappe${mappenFrage()}`);
    if (!antwort.ok) return null;
    const mappe = (await antwort.json()) as MappeAntwort & { am_mac?: boolean };
    if (mappe.am_mac !== true) return null;
    const eintrag = (mappe.skizzen ?? []).find((s) => s?.name === name);
    const bild = await holen(`./skizze${mappenFrage({ name })}`);
    if (!bild.ok) return null;
    const ueber = typeof eintrag?.ueber === 'string' && eintrag.ueber ? eintrag.ueber : null;
    let unterlage: Blob | undefined;
    const auftrag = ueber ? UNTERLAGE_AUS_AUFTRAG.exec(ueber) : null;
    if (auftrag) {
      const u = await holen(new URL(`/bruecke/jobs/${auftrag[1]}/artifacts/${encodeURIComponent(auftrag[2]!)}`, location.href).href);
      if (u.ok) unterlage = await u.blob();
    }
    const bemerkung = typeof eintrag?.bemerkung === 'string' && eintrag.bemerkung ? eintrag.bemerkung : null;
    return { skizze: await bild.blob(), unterlage, info: { ueber, bemerkung } };
  };
}

/**
 * Bauplan «Neue Knoten» F2 (21.10.2026): die Standpunkte für die Einstellungen am Knoten «Kamera»,
 * gerechnet vom Visbox-Server mit derselben Funktion wie der Auftrag. Die Mappe dieser Seite
 * (`?ordner=`, sonst die zuletzt geöffnete) — wie Skizzen und Modell.
 */
export function standpunkteAbfrageDerMappe(): StandpunkteAbfrage {
  return async (wahl) => {
    const mappe = mappenFrage();
    const such = standpunkteSuchteil(wahl);
    const antwort = await fetch(`./standpunkte${mappe ? `${mappe}&${such}` : `?${such}`}`);
    if (antwort.status === 404) return null;
    if (!antwort.ok) throw new Error(await fehlerSatz(antwort));
    const roh = (await antwort.json()) as Partial<HeimStandpunkte>;
    return { standpunkte: Array.isArray(roh.standpunkte) ? roh.standpunkte : [], satz: typeof roh.satz === 'string' ? roh.satz : '' };
  };
}
