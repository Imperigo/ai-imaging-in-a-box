import type { JobQaJeKamera, NodeLauf } from './vis-runtime';

/**
 * A1521: Was vom Urteil eines Laufs bleibt, wenn die Datei seines Bilds nicht mehr die beurteilte ist. Reine
 * Rechnung; geholt wird in `bild-stand.ts`.
 */

/** Was die Gegenseite zu einem Bild sagt (`X-Bild-Stand`). Fehlt es, weiss sie nichts davon. */
export type BildStand = 'gleich' | 'geaendert' | 'unbekannt';

/** Derselbe Satz wie auf der Visbox-Seite (`SATZ_BILD_GEAENDERT`, server.py). */
export const BILD_GEAENDERT_SATZ =
  'Bild geändert, Urteil gilt nicht: Die Datei ist nicht mehr dieselbe wie beim Urteil. Liegt die ursprüngliche wieder an ihrem Ort, gilt es wieder.';
export const STAND_UNBEKANNT_SATZ =
  'Stand unbekannt: Zu diesem Lauf gibt es keine Prüfsumme. Ob das Bild noch das beurteilte ist, lässt sich nicht sagen.';

export function istBildGeaendert(qa: { verdict: { reason?: string | undefined } } | undefined): boolean {
  return qa?.verdict.reason === BILD_GEAENDERT_SATZ;
}

/** Der Stand eines Bilds, wo nur Auftrag und Name bekannt sind. */
export function standDesBilds(s: { laeufe: Record<string, NodeLauf>; verlauf: Record<string, readonly NodeLauf[]> }, jobId: string, bild: string) {
  return [...Object.values(s.laeufe), ...Object.values(s.verlauf).flat()].find((l) => l.jobId === jobId)?.bildStaende?.[bild];
}

type Urteil = NonNullable<NodeLauf['urteilZumBild']>;

/** Die Angaben je Kamera, ohne Urteil und Messung dort, wo das Bild ein anderes ist. */
function jeKamera(liste: JobQaJeKamera[], bilder: readonly string[], anders: (bild: string) => boolean): JobQaJeKamera[] {
  let i = 0;
  return liste.map((k) => {
    // Welche Bilder zu welcher Kamera gehoeren: gezaehlt wie in `bilderJeStandpunkt` (varianten.ts).
    const n = typeof k.bilder_ist === 'number' ? k.bilder_ist : k.lieferstatus === 'geliefert' || k.lieferstatus === undefined ? 1 : 0;
    // Gibt es nur eine Kamera, gehören ihr alle Bilder, auch wenn der Lieferstatus keine Zahl nennt.
    const eigene = liste.length === 1 ? bilder : bilder.slice(i, i + n);
    i += n;
    if (!eigene.some(anders)) return k;
    const { geometry: _g, style: _s, deckung: _d, ...rest } = k;
    return rest as JobQaJeKamera;
  });
}

/** Der Lauf mit dem Stand dieses Bilds; aendert sich nichts, derselbe Gegenstand. */
export function urteilNachStand(l: NodeLauf, bild: string, stand: BildStand | undefined): NodeLauf {
  const merk = stand === 'geaendert' || stand === 'unbekannt' ? stand : undefined;
  if (l.bildStaende?.[bild] === merk) return l;
  const { [bild]: _weg, ...uebrige } = l.bildStaende ?? {};
  const staende = merk ? { ...uebrige, [bild]: merk } : uebrige;
  // Das Urteil des Laufs bleibt aufgehoben: Liegt das alte Bild wieder da, gilt es wieder.
  const echt: Urteil = l.urteilZumBild ?? { qa: l.qa, qaJeKamera: l.qaJeKamera };
  const anders = (b: string) => staende[b] === 'geaendert';
  const bilder = l.bilder ?? (l.bild ? [l.bild] : []);
  const irgendeines = Object.values(staende).includes('geaendert');
  return {
    ...l,
    bildStaende: staende,
    urteilZumBild: irgendeines ? echt : undefined,
    qa: l.bild && anders(l.bild) ? { verdict: { passed: false, reason: BILD_GEAENDERT_SATZ } } : echt.qa,
    qaJeKamera: irgendeines && echt.qaJeKamera ? jeKamera(echt.qaJeKamera, bilder, anders) : echt.qaJeKamera,
  } as NodeLauf;
}
