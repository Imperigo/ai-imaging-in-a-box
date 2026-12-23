// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { BridgeBild } from '../../kosmo-orbit/src/modules/vis/BridgeBild';
import { NACHFRAGEN_MS } from '../../kosmo-orbit/src/modules/vis/bild-stand';
import { BILD_GEAENDERT_SATZ, urteilNachStand } from '../../kosmo-orbit/src/modules/vis/bild-urteil';
import { deckungDerReihe, deckungUrteilDesLaufs } from '../../kosmo-orbit/src/modules/vis/grossansicht';
import { variantenZellen, type VariantenBestellung } from '../../kosmo-orbit/src/modules/vis/varianten';
import { qaUrteil, sterneAusQa } from '../../kosmo-orbit/src/modules/vis/varianten-diff';
import { useVisRuntime, type NodeLauf } from '../../kosmo-orbit/src/modules/vis/vis-runtime';

/**
 * A1521: Bild und Urteil wechseln im selben Schritt; eine Brücke ohne Stand (KosmoOrbit) bekommt wie bisher eine
 * einzige Anfrage je Bild.
 */
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const JOB = 'vis-1790000000-abc123';
const GUT = { verdict: { passed: true, reason: 'Geometrie 0.9' }, geometry: { geometry_fidelity: 0.9 } };
const LAUF = {
  jobId: JOB,
  memoKey: 'x',
  status: 'fertig',
  bild: 'a.png',
  bilder: ['a.png', 'b.png'],
  qa: GUT,
  qaJeKamera: [
    { kamera: 'Süd', bilder_ist: 1, geometry: { geometry_fidelity: 0.9, passed: true } },
    { kamera: 'West', bilder_ist: 1, geometry: { geometry_fidelity: 0.8, passed: true } },
  ],
} as unknown as NodeLauf;

let anfragen: (string | null)[] = [];
let antwort: { stand?: string; marke?: string } = {};
let nummer = 0;
let root: Root;
let feld: HTMLDivElement;

beforeEach(() => {
  vi.useFakeTimers();
  anfragen = [];
  nummer = 0;
  useVisRuntime.setState({ laeufe: { r: LAUF }, verlauf: { r: [LAUF] } });
  URL.createObjectURL = () => `blob:${++nummer}`;
  URL.revokeObjectURL = () => {};
  vi.stubGlobal('fetch', async (_w: string, o?: RequestInit) => {
    const marke = new Headers(o?.headers).get('If-None-Match');
    anfragen.push(marke);
    const headers = new Headers(antwort.stand ? { 'X-Bild-Stand': antwort.stand, ETag: antwort.marke! } : {});
    return marke && marke === antwort.marke ? new Response(null, { status: 304, headers }) : new Response('bild', { headers });
  });
  feld = document.createElement('div');
  document.body.append(feld);
  root = createRoot(feld);
});
afterEach(() => {
  act(() => root.unmount());
  feld.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const zeichne = async (zahl = 1) => {
  await act(async () => {
    root.render(<>{Array.from({ length: zahl }, (_, i) => <BridgeBild key={i} jobId={JOB} imageName="a.png" alt="Bild" testid={`b${i}`} />)}</>);
    await vi.advanceTimersByTimeAsync(0);
  });
};
const warte = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const quellen = () => [...feld.querySelectorAll('img')].map((i) => i.getAttribute('src'));

describe('Bild und Stand', () => {
  it('teilt ein Bild unter allen Anzeigen und fragt mit der Marke nach', async () => {
    antwort = { stand: 'gleich', marke: '"1"' };
    await zeichne(2);
    expect(quellen()).toEqual(['blob:1', 'blob:1']);
    await warte(NACHFRAGEN_MS);
    expect(anfragen).toEqual([null, '"1"']);
    expect(quellen()).toEqual(['blob:1', 'blob:1']);
    expect(useVisRuntime.getState().laeufe.r).toBe(LAUF);
  });

  it('wechselt überall zugleich und nimmt dem Lauf und dem Verlauf das Urteil', async () => {
    antwort = { stand: 'gleich', marke: '"1"' };
    await zeichne(2);
    antwort = { stand: 'geaendert', marke: '"2"' };
    await warte(NACHFRAGEN_MS);
    expect(quellen()).toEqual(['blob:2', 'blob:2']);
    const s = useVisRuntime.getState();
    for (const l of [s.laeufe.r!, s.verlauf.r![0]!]) expect(qaUrteil(l.qa)).toBe('bild-geaendert');
  });

  it('behält den Stand, wenn der Lauf noch einmal geholt wird', async () => {
    antwort = { stand: 'geaendert', marke: '"2"' };
    await zeichne();
    await act(async () => useVisRuntime.setState({ laeufe: { r: { ...LAUF }, zwei: { ...LAUF } } }));
    const { laeufe } = useVisRuntime.getState();
    expect([laeufe.r!, laeufe.zwei!].map((l) => qaUrteil(l.qa))).toEqual(['bild-geaendert', 'bild-geaendert']);
  });

  it('fragt eine Brücke ohne Stand nur einmal', async () => {
    antwort = {};
    await zeichne();
    await warte(NACHFRAGEN_MS * 3);
    window.dispatchEvent(new Event('focus'));
    await warte(0);
    expect(anfragen).toEqual([null]);
    expect(useVisRuntime.getState().laeufe.r).toBe(LAUF);
  });

  it('fragt nicht mehr, wenn niemand das Bild zeigt', async () => {
    antwort = { stand: 'gleich', marke: '"1"' };
    await zeichne();
    await act(async () => root.render(null));
    await warte(NACHFRAGEN_MS * 2);
    expect(anfragen).toHaveLength(1);
  });
});

describe('Urteil nach dem Stand', () => {
  it('gilt für das ausgetauschte Bild nicht, für das andere weiter', () => {
    const l = urteilNachStand(LAUF, 'b.png', 'geaendert');
    expect(l.qa).toBe(GUT);
    expect(l.qaJeKamera!.map((k) => !!k.geometry)).toEqual([true, false]);
    const zellen = variantenZellen(
      { zeilen: ['Süd', 'West'], gruppen: [{ laufId: 'r', standpunkte: ['Süd', 'West'], stimmung: '', entwurf: 1 }] } as unknown as VariantenBestellung,
      { r: l },
    ).filter((z) => z.bild);
    expect(zellen.map((z) => z.urteil)).toContain('bild-geaendert');
    expect(zellen.filter((z) => z.urteil === 'bild-geaendert').map((z) => z.bild)).toEqual(['b.png']);
  });

  it('kommt unverändert zurück, wenn das alte Bild wieder daliegt', () => {
    const zwei = urteilNachStand(urteilNachStand(LAUF, 'a.png', 'geaendert'), 'b.png', 'geaendert');
    expect(zwei.qa!.verdict.reason).toBe(BILD_GEAENDERT_SATZ);
    expect(sterneAusQa(zwei.qa)).toBe(0);
    const zurueck = urteilNachStand(urteilNachStand(zwei, 'a.png', 'gleich'), 'b.png', 'gleich');
    expect([zurueck.qa, zurueck.qaJeKamera, zurueck.urteilZumBild]).toEqual([LAUF.qa, LAUF.qaJeKamera, undefined]);
  });

  it('bleibt bei unbekanntem Stand stehen', () => {
    const l = urteilNachStand(LAUF, 'a.png', 'unbekannt');
    expect(l.qa).toBe(GUT);
    expect(l.bildStaende).toEqual({ 'a.png': 'unbekannt' });
  });

  const FORM = 'FORM WEICHT VOM GRUNDBILD AB, Kamera \'a\': 15 %';
  const form = (deckung: (number | undefined)[], hinweise: string[] = []) =>
    ({
      ...LAUF,
      stufe: 'variante',
      bilder: ['a.png', 'b.png', 'c.png'].slice(0, deckung.length),
      qa: { verdict: { ...GUT.verdict, hinweise } },
      qaJeKamera: deckung.map((d, i) => ({ kamera: 'abc'[i], bilder_ist: 1, ...(d === undefined ? {} : { deckung: d }) })),
    }) as unknown as NodeLauf;

  it.each([
    ['die Zahl', form([0.15, 0.4])],
    ['der Satz des Ergebnisses', form([undefined, 0.4], [FORM])],
  ])('sagt nach dem Tausch nie «deckungsgleich» aus der Zahl der anderen Kamera (%s)', (_n, lauf) => {
    expect(deckungUrteilDesLaufs(lauf)).toBe('weicht-ab');
    const l = urteilNachStand(lauf, 'a.png', 'geaendert');
    expect([deckungUrteilDesLaufs(l), deckungDerReihe([l]).urteil]).toEqual(['ungemessen', 'ungemessen']);
    expect(deckungUrteilDesLaufs(urteilNachStand(l, 'a.png', 'gleich'))).toBe('weicht-ab');
  });

  it('lässt die Form des Hauptbilds stehen, wenn ein anderes getauscht wird', () => {
    expect(deckungUrteilDesLaufs(urteilNachStand(form([0.4, 0.15]), 'b.png', 'geaendert'))).toBe('deckungsgleich');
    // Drei Kameras, das Hauptbild ungemessen: Bleibt nach dem Tausch eine einzige Zahl übrig, gilt sie nicht für es.
    expect(deckungUrteilDesLaufs(urteilNachStand(form([undefined, 0.4, 0.4]), 'b.png', 'geaendert'))).toBe('ungemessen');
    // Zwei Kameras: Die einzige Zahl gehört dem getauschten Bild.
    expect(deckungUrteilDesLaufs(urteilNachStand(form([undefined, 0.4]), 'b.png', 'geaendert'))).toBe('ungemessen');
  });

  it('nimmt die Messung auch, wenn der Lieferstatus keine Zahl nennt', () => {
    const lauf = { ...LAUF, bilder: ['a.png'], qaJeKamera: [{ kamera: 'a', lieferstatus: null, bilder_ist: null, deckung: 0.4, geometry: { passed: true } }] } as unknown as NodeLauf;
    const l = urteilNachStand(lauf, 'a.png', 'geaendert');
    expect(deckungUrteilDesLaufs(l)).toBe('ungemessen');
    expect(l.qaJeKamera![0]!.geometry).toBeUndefined();
  });

  it.each([['ohne Angaben je Kamera', undefined], ['mit Kameras ohne Urteil', [{ kamera: 'Süd', bilder_ist: 1 }, { kamera: 'West', bilder_ist: 1 }]]])(
    'steht «Bild geändert» nur am getauschten Bild der Varianten (%s)',
    (_n, qaJeKamera) => {
      const bestellung = { zeilen: ['Süd', 'West'], gruppen: [{ laufId: 'r', standpunkte: ['Süd', 'West'], stimmung: '', entwurf: 1 }] } as unknown as VariantenBestellung;
      const urteile = (l: NodeLauf) => variantenZellen(bestellung, { r: l }).map((z) => z.urteil);
      const lauf = { ...LAUF, qaJeKamera } as unknown as NodeLauf;
      expect(urteile(lauf)).toEqual(['bestanden', 'bestanden']);
      expect(urteile(urteilNachStand(lauf, 'a.png', 'geaendert'))).toEqual(['bild-geaendert', 'bestanden']);
      expect(urteile(urteilNachStand(lauf, 'b.png', 'geaendert'))).toEqual(['bestanden', 'bild-geaendert']);
      expect(urteile(urteilNachStand(urteilNachStand(lauf, 'a.png', 'geaendert'), 'b.png', 'geaendert'))).toEqual(['bild-geaendert', 'bild-geaendert']);
    },
  );
});
