// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { BildKachel } from '../../kosmo-orbit/src/modules/vis/NodeCanvas';
import { BridgeBild } from '../../kosmo-orbit/src/modules/vis/BridgeBild';
import { NACHFRAGEN_MS, NOCHMALS_MS } from '../../kosmo-orbit/src/modules/vis/bild-stand';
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
let antwort: { stand?: string; marke?: string; inhalt?: string; weg?: boolean } = {};
// jsdom liest den Blob von `Response.blob()` nicht; darum ein eigener.
const antwortMit = (inhalt: string, headers: Headers) => ({ ok: true, status: 200, headers, blob: async () => new Blob([inhalt]) });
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
    if (antwort.weg) throw new TypeError('nicht erreichbar');
    const headers = new Headers(antwort.stand ? { 'X-Bild-Stand': antwort.stand, ETag: antwort.marke! } : {});
    return marke && marke === antwort.marke ? new Response(null, { status: 304, headers }) : antwortMit(antwort.inhalt ?? 'bild', headers);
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

  // A1613 (B2 aus der Lesung zu A1602): Das Bild bleibt dasselbe, nur sein Stand ist jetzt bekannt.
  it.each(['gleich', 'geaendert'])('übernimmt den Stand «%s», wenn die Prüfsumme später dazukommt', async (stand) => {
    antwort = { stand: 'unbekannt', marke: '"1"' };
    await zeichne();
    const lauf = () => useVisRuntime.getState().laeufe.r!;
    expect(lauf().bildStaende).toEqual({ 'a.png': 'unbekannt' });
    antwort = { stand, marke: '"1"' };
    await warte(NACHFRAGEN_MS);
    expect(quellen()).toEqual(['blob:1']);
    expect(lauf().bildStaende).toEqual(stand === 'gleich' ? {} : { 'a.png': stand });
    // Auch wenn die Station den Lauf danach noch einmal holt.
    await act(async () => useVisRuntime.setState({ laeufe: { r: { ...LAUF } } }));
    expect(lauf().bildStaende?.['a.png']).toBe(stand === 'gleich' ? undefined : stand);
  });

  describe('mit einem Browser, der zeichnet', () => {
    let zeichenbar = true;
    beforeEach(() => {
      zeichenbar = true;
      Object.assign(Image.prototype, { decode: () => (zeichenbar ? Promise.resolve() : Promise.reject(new Error('kaputt'))) });
      Object.assign(Blob.prototype, { text(this: Blob) { return Promise.resolve(inhaltVon(this)); } });
    });
    afterEach(() => {
      delete (Image.prototype as { decode?: unknown }).decode;
      delete (Blob.prototype as { text?: unknown }).text;
    });
    const inhaltVon = (_b: Blob) => (antwort.inhalt ?? '').slice(-8);

    it('zeigt ein fertiges PNG sofort', async () => {
      antwort = { stand: 'gleich', marke: '"1"' };
      await zeichne();
      antwort = { stand: 'geaendert', marke: '"2"', inhalt: 'bildIEND\u00aeB`\u0082' };
      await warte(NACHFRAGEN_MS);
      expect(quellen()).toEqual(['blob:2']);
    });

    it('zeigt ein JPEG unter dem Namen .png, sobald die Datei stillhält', async () => {
      antwort = { stand: 'gleich', marke: '"1"' };
      await zeichne();
      antwort = { stand: 'geaendert', marke: '"2"', inhalt: 'jpeg-inhalt' };
      await warte(NACHFRAGEN_MS);
      expect(quellen(), 'vielleicht noch im Schreiben').toEqual(['blob:1']);
      expect(useVisRuntime.getState().laeufe.r, 'Bild und Urteil zusammen').toBe(LAUF);
      await warte(NOCHMALS_MS);
      expect(quellen()).toEqual(['blob:3']);
      expect(qaUrteil(useVisRuntime.getState().laeufe.r!.qa)).toBe('bild-geaendert');
    });

    it('wartet weiter, solange die Datei noch wächst', async () => {
      antwort = { stand: 'gleich', marke: '"1"' };
      await zeichne();
      antwort = { stand: 'geaendert', marke: '"2"', inhalt: 'halb' };
      await warte(NACHFRAGEN_MS);
      antwort = { stand: 'geaendert', marke: '"3"', inhalt: 'mehr' };
      await warte(NOCHMALS_MS);
      expect(quellen()).toEqual(['blob:1']);
      antwort = { stand: 'geaendert', marke: '"4"', inhalt: 'ganzIEND\u00aeB`\u0082' };
      await warte(NOCHMALS_MS);
      expect(quellen()).toEqual(['blob:4']);
    });

    it('sagt es, wenn die Datei gar kein Bild ist', async () => {
      antwort = { stand: 'gleich', marke: '"1"' };
      await zeichne();
      zeichenbar = false;
      antwort = { stand: 'geaendert', marke: '"2"', inhalt: 'text' };
      await warte(NACHFRAGEN_MS + NOCHMALS_MS);
      expect(quellen()).toEqual([]);
      expect(feld.textContent).toContain('Bild nicht ladbar');
    });
  });

  it('fragt auch bei unbekanntem Stand nach und zeigt das neue Bild', async () => {
    antwort = { stand: 'unbekannt', marke: '"1"' };
    await zeichne();
    antwort = { stand: 'unbekannt', marke: '"2"' };
    await warte(NACHFRAGEN_MS);
    expect(quellen()).toEqual(['blob:2']);
    expect(useVisRuntime.getState().laeufe.r!.bildStaende).toEqual({ 'a.png': 'unbekannt' });
  });

  it('holt ein nicht geladenes Bild noch einmal, sobald eine weitere Anzeige es braucht', async () => {
    antwort = { weg: true };
    await zeichne();
    antwort = {};
    await zeichne(2);
    expect(quellen()).toEqual(['blob:1', 'blob:1']);
  });

  it('fragt nicht mehr, wenn niemand das Bild zeigt', async () => {
    antwort = { stand: 'gleich', marke: '"1"' };
    await zeichne();
    await act(async () => root.render(null));
    await warte(NACHFRAGEN_MS * 2);
    expect(anfragen).toHaveLength(1);
  });
});

describe('Bildvergleich', () => {
  it.each([['unbekannt', 'Stand unbekannt'], ['geaendert', 'QA gilt nicht']])('nennt den Stand «%s»', async (stand, wort) => {
    antwort = { stand, marke: '"2"' };
    const Kachel = () => <BildKachel jobId={JOB} bild="a.png" qa={useVisRuntime((s) => s.laeufe.r!.qa)} alt="Bild" />;
    await act(async () => {
      root.render(<Kachel />);
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(feld.textContent).toContain(wort);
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
