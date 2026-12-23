import { useCallback, useEffect, useSyncExternalStore } from 'react';
import { urteilNachStand } from './bild-urteil';
import { bildBlob, type BildKopf } from './vis-jobs';
import { useVisRuntime, type NodeLauf } from './vis-runtime';

/**
 * A1521 (Visbox, 23.12.2026): Wird die Datei eines gerechneten Bilds ausgetauscht, zeigt die offene
 * Knotenansicht das neue, und das alte Urteil gilt nicht mehr.
 *
 * Alle Anzeigen desselben Bilds teilen sich hier EIN geholtes Bild. Sonst stuende im Knoten das neue und im
 * Verlauf darunter das alte. Der Stand gegenueber dem Urteil kommt mit dem Bild in derselben Antwort
 * (`X-Bild-Stand`), und beides wechselt im selben Schritt: nie das neue Bild unter dem alten Urteil.
 *
 * Nachgefragt wird nur, wo die Gegenseite einen Stand nennt (Visbox). Eine Bruecke, die das nicht tut, bekommt wie
 * bisher eine einzige Anfrage je Bild.
 */

/** So oft wird nachgefragt; mit dem Holen bleibt es unter den zehn Sekunden der Visbox-Seite. */
export const NACHFRAGEN_MS = 8000;
/** So schnell noch einmal, wenn eine Datei vielleicht noch geschrieben wird. */
export const NOCHMALS_MS = 1000;

export interface GeholtesBild {
  url: string | null;
  fehler: boolean;
}
const LEER: GeholtesBild = { url: null, fehler: false };

interface Eintrag {
  jobId: string;
  name: string;
  /** Wie viele Anzeigen das Bild gerade brauchen. */
  zahl: number;
  bild: GeholtesBild;
  kopf: BildKopf;
  laeuft: boolean;
  /** Die Marke einer Datei, die noch nicht ganz aussieht: Kommt sie noch einmal gleich, gilt sie. */
  wartet?: string | undefined;
}

const eintraege = new Map<string, Eintrag>();
const hoerer = new Set<() => void>();
let takt: ReturnType<typeof setInterval> | null = null;
let lausche: (() => void) | null = null;

const schluessel = (jobId: string, name: string) => `${jobId}/${name}`;
const melde = () => hoerer.forEach((h) => h());

/** Laesst sich das Bild zeichnen? Ohne `decode` (Proben ohne Browser) gilt es als lesbar. */
async function lesbar(url: string): Promise<boolean> {
  const bild = new Image();
  if (typeof bild.decode !== 'function') return true;
  bild.src = url;
  return bild.decode().then(
    () => true,
    () => false,
  );
}

/** Ein PNG endet mit seinem Schlussblock. Fehlt er, wird die Datei vielleicht gerade erst geschrieben: Chromium
 *  zeichnet auch ein abgeschnittenes Bild, unten leer. */
async function sicherGanz(blob: Blob): Promise<boolean> {
  return typeof Image.prototype.decode !== 'function' || (await blob.slice(-8).text()).startsWith('IEND');
}

async function hole(e: Eintrag): Promise<void> {
  if (e.laeuft) return;
  e.laeuft = true;
  const gilt = () => eintraege.get(schluessel(e.jobId, e.name)) === e;
  let neu: string | null = null;
  try {
    const kopf: BildKopf = e.bild.url && e.kopf.marke ? { marke: e.kopf.marke } : {};
    const blob = await bildBlob(e.jobId, e.name, kopf);
    if (!gilt()) return;
    if (kopf.unveraendert) {
      // Dasselbe Bild, aber sein Stand kann erst jetzt bekannt sein.
      if (kopf.stand && kopf.stand !== e.kopf.stand) {
        e.kopf = { ...e.kopf, stand: kopf.stand };
        merkeStand(e);
      }
      return;
    }
    neu = URL.createObjectURL(blob);
    // Beim ersten Holen zeigt das `<img>` selbst, was es kann. Ein Austausch wartet, bis das neue Bild ganz da ist.
    let kaputt = false;
    if (e.bild.url || e.bild.fehler) {
      kaputt = !(await lesbar(neu));
      const ganz = await sicherGanz(blob);
      if (!gilt()) return;
      if ((kaputt || !ganz) && e.wartet !== kopf.marke) {
        // Bleibt die Datei eine Sekunde gleich, ist sie fertig, etwa ein JPEG unter dem Namen .png.
        e.wartet = kopf.marke;
        setTimeout(() => gilt() && void hole(e), NOCHMALS_MS);
        return;
      }
    }
    const alt = e.bild.url;
    e.wartet = undefined;
    e.kopf = kopf;
    e.bild = kaputt ? { url: null, fehler: true } : { url: neu, fehler: false };
    if (!kaputt) neu = null;
    merkeStand(e);
    melde();
    if (alt) URL.revokeObjectURL(alt);
    if (kopf.stand) starteTakt();
  } catch {
    // Ein Aussetzer beim Nachfragen nimmt das gezeigte Bild nicht weg.
    if (gilt() && !e.bild.url) {
      e.bild = { url: null, fehler: true };
      melde();
    }
  } finally {
    if (neu) URL.revokeObjectURL(neu);
    e.laeuft = false;
  }
}

function frageNach(): void {
  if (document.hidden) return;
  for (const e of eintraege.values()) if (e.kopf.stand) void hole(e);
}

function starteTakt(): void {
  if (takt) return;
  takt = setInterval(frageNach, NACHFRAGEN_MS);
  window.addEventListener('focus', frageNach);
  document.addEventListener('visibilitychange', frageNach);
}

function haltTakt(): void {
  if (!takt) return;
  clearInterval(takt);
  takt = null;
  window.removeEventListener('focus', frageNach);
  document.removeEventListener('visibilitychange', frageNach);
}

function brauche(jobId: string, name: string): () => void {
  const k = schluessel(jobId, name);
  let e = eintraege.get(k);
  if (!e) {
    e = { jobId, name, zahl: 0, bild: LEER, kopf: {}, laeuft: false };
    eintraege.set(k, e);
    // Holt die Station denselben Lauf noch einmal, bringt er sein Urteil von damals mit: Der Stand gehoert wieder dazu.
    lausche ??= useVisRuntime.subscribe(() => {
      for (const x of [...eintraege.values()]) if (x.bild.url) merkeStand(x);
    });
    void hole(e);
  } else if (e.bild.fehler) void hole(e); // die Gegenseite war vielleicht nur kurz weg
  const mein = e;
  mein.zahl += 1;
  return () => {
    mein.zahl -= 1;
    if (mein.zahl > 0) return;
    eintraege.delete(k);
    if (mein.bild.url) URL.revokeObjectURL(mein.bild.url);
    if (eintraege.size > 0) return;
    haltTakt();
    lausche?.();
    lausche = null;
  };
}

/** Das Bild eines Laufs, geholt und aktuell gehalten, solange es jemand zeigt. */
export function useGeholtesBild(jobId: string, name: string): GeholtesBild {
  useEffect(() => brauche(jobId, name), [jobId, name]);
  const lies = useCallback(() => eintraege.get(schluessel(jobId, name))?.bild ?? LEER, [jobId, name]);
  return useSyncExternalStore(abonniere, lies, lies);
}

function abonniere(h: () => void): () => void {
  hoerer.add(h);
  return () => hoerer.delete(h);
}

/** Den Stand an jeden Lauf dieses Auftrags schreiben, am Knoten wie im Verlauf. Steht er schon da, geschieht nichts. */
function merkeStand(e: Eintrag): void {
  const neu = (l: NodeLauf) => (l.jobId === e.jobId ? urteilNachStand(l, e.name, e.kopf.stand) : l);
  const trifft = (l: NodeLauf) => neu(l) !== l;
  const { laeufe, verlauf } = useVisRuntime.getState();
  if (Object.values(laeufe).some(trifft)) {
    useVisRuntime.setState({ laeufe: Object.fromEntries(Object.entries(laeufe).map(([k, l]) => [k, neu(l)])) });
  }
  if (Object.values(verlauf).some((r) => r.some(trifft))) {
    useVisRuntime.setState((s) => ({ verlauf: Object.fromEntries(Object.entries(s.verlauf).map(([k, r]) => [k, r.map(neu)])) }));
  }
}
