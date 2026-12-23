// @vitest-environment jsdom
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { History, KosmoDoc, setzeModellGlb, VARIANTEN_TYP, type VisGraph } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { NodeCanvas } from '../../kosmo-orbit/src/modules/vis/NodeCanvas';
import { registriereHeimStandpunkte } from '../../kosmo-orbit/src/modules/vis/heim-standpunkte';
import { registriereModellLaden, setzeModellLadeZustand } from '../../kosmo-orbit/src/modules/vis/modell-laden';
import { startGraphAnlegen } from '../../kosmo-orbit/src/modules/vis/start-graph';
import { useVariantenBestellung, VARIANTE_STAND_SATZ, variantenStandText, varianteWaehlen, zellenSchluessel } from '../../kosmo-orbit/src/modules/vis/varianten';
import { useVisRuntime } from '../../kosmo-orbit/src/modules/vis/vis-runtime';
import { registriereSkizzenQuelle, aktualisiereSkizzen } from '../../kosmo-orbit/src/modules/vis/skizze-quelle';
import { ladeMappe, ladeWirt } from '../src/mappe';

/**
 * A1639: Ein Bild aus dem Varianten-Knoten steht als «veraltet», sobald dieselbe Bestellung heute ein anderes
 * gäbe. Gefahren über den Weg des Produkts: `ladeMappe` legt das Modell, `vis.varianten` bestellt, die
 * Knotenansicht fragt nach, zeigt die Bilder und holt sie nach dem Neuladen wieder.
 */
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** Ein lesbares glb mit einem Dreieck; `x` sind die Koordinaten. */
function glb(x: number[]): ArrayBuffer {
  const js = new TextEncoder().encode(JSON.stringify({ asset: { version: '2.0' } }).padEnd(28, ' '));
  const buf = new ArrayBuffer(12 + 8 + js.length + 8 + x.length * 4);
  const dv = new DataView(buf);
  [0x46546c67, 2, buf.byteLength, js.length, 0x4e4f534a].forEach((w, i) => dv.setUint32(i * 4, w, true));
  new Uint8Array(buf, 20).set(js);
  dv.setUint32(20 + js.length, x.length * 4, true);
  dv.setUint32(24 + js.length, 0x004e4942, true);
  x.forEach((w, i) => dv.setFloat32(28 + js.length + i * 4, w, true));
  return buf;
}
const HAUS = [1, 0, 0, 0, 2, 0, 0, 0, 3];

/** Was der Heim-PC gerade hat. */
let heim: { glb: ArrayBuffer | null; hochachse: string | null; umriss: boolean };
let jobs: Record<string, unknown>;
let root: Root | null = null;
let ort: HTMLElement;
let graphId: string;

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
const STANDPUNKTE = (['s', 'sSE', 'nNW'] as const).map((kuerzel, i) => ({
  kuerzel, name: ['Süd', 'Südost', 'Nordwest'][i]!, art: 'frontal', abstand_m: 20, auge: [0, 0, 1.6], blick_auf: [0, 0, 0], vollstaendig: true, begruendung: '',
}));

function heimPc(e: RequestInfo | URL, i?: RequestInit): Response {
  const weg = String(e);
  if (weg.startsWith('./modell.glb')) return new Response(heim.glb!.slice(0));
  if (weg.startsWith('./mappe')) {
    return json({
      ort: 'o1', name: 'haus', mappe: 'haus', glb: !!heim.glb, huellbox_m: heim.glb && heim.umriss ? [[0, 0, 0], [8, 5, 3]] : null, hochachse: heim.hochachse,
      grund: '', huellbox_vermerk: '', herkunft: 'glb', bauteile: 1, fassung: 1, standpunkte: { standpunkte: STANDPUNKTE, satz: '' },
    });
  }
  if (weg.endsWith('/bruecke/jobs') && i?.method === 'POST') {
    const szene = JSON.parse(String((i.body as FormData).get('scene'))) as { cameras: unknown; cameras_auto?: { richtungen: string[] } };
    const job_id = `vis-1790500000-a0000${Object.keys(jobs).length + 1}`;
    const bilder = Array.isArray(szene.cameras) ? (szene.cameras as { name: string }[]).map((k) => `${k.name}.png`) : (szene.cameras_auto?.richtungen ?? ['s', 'sSE', 'nNW']).map((k) => `${k}.png`);
    jobs[job_id] = {
      job_id, scene: 's.json', created_at: '2026-12-24T08:00:00Z', idle_window_only: false, status: 'done',
      result: {
        job_id, images: bilder, lieferstatus: 'geliefert', engine_used: 'z-image-turbo', engine_license: 'Apache-2.0',
        qa: { verdict: { passed: job_id.endsWith('1'), reason: 'Form weicht ab' } },
      },
    };
    return json({ ...(jobs[job_id] as object), status: 'queued', result: undefined });
  }
  if (weg.endsWith('.png')) return new Response('bild');
  const job = jobs[weg.split('/').at(-1)!];
  return job ? json(job) : json({}, 404);
}

const graph = () => useProject.getState().doc.get<VisGraph>(graphId)!;
const knoten = (typ: string) => graph().nodes.find((n) => n.typ === typ)!;
const stelle = (typ: string, params: Record<string, unknown>) =>
  act(async () => { useProject.getState().runCommand('vis.nodeParametrieren', { graphId, nodeId: knoten(typ).id, params }); });
const nochmals = () => act(async () => { await ladeMappe(); });

async function zeige(): Promise<void> {
  root = createRoot(ort);
  await act(async () => { root!.render(createElement(NodeCanvas, { graphId })); });
  await act(async () => { await vi.advanceTimersByTimeAsync(100); });
}

async function bestelle(...stimmungen: string[]): Promise<void> {
  const vorher = Object.keys(jobs).length;
  await act(async () => { useProject.getState().runCommand('vis.varianten', { nodeId: knoten(VARIANTEN_TYP).id, stimmungen }); });
  await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
  expect(Object.keys(jobs)).toHaveLength(vorher + stimmungen.length);
  expect(lies().length).toBeGreaterThan(0);
}

/** Die Seite wird neu geladen: Nur das gesicherte Dokument und die Aufträge am Heim-PC bleiben. */
async function ladeNeu(aendern: (g: VisGraph) => VisGraph = (g) => g): Promise<void> {
  const gesichert = aendern(JSON.parse(JSON.stringify(graph())) as VisGraph);
  await act(async () => { root!.unmount(); });
  setzeModellGlb(null);
  setzeModellLadeZustand({ stand: 'leer' });
  const doc = new KosmoDoc();
  doc.apply([{ id: gesichert.id, before: null, after: gesichert as never }]);
  useProject.setState({ doc, history: new History(), journal: [], revision: 0, activeStoreyId: null, selection: [] });
  useVisRuntime.setState({ laeufe: {} });
  useVariantenBestellung.setState({ bestellungen: {} });
  await zeige();
  await nochmals();
}

/** Je Bild, was in der Übersicht für Claude steht: [Stimmung · Standpunkt, Stand]. */
function lies(): [string, string][] {
  return variantenStandText(graphId, knoten(VARIANTEN_TYP).id).split('\n').filter((z) => /^«.*fertig/.test(z)).map((z) => {
    const [, standpunkt, stimmung] = /^«(.+?)» · (\S+)/.exec(z)!;
    return [`${stimmung} · ${standpunkt}`, z.includes('veraltet') ? 'veraltet' : z.includes('Stand unbekannt') ? 'unbekannt' : 'gilt'];
  });
}
const marken = (teil: string) => [...ort.querySelectorAll(`[data-testid^="${teil}"][data-testid$="-stand"]`)].map((e) => e.textContent);
const alle = () => [...new Set(lies().map(([, s]) => s))];
const text = () => ort.querySelector('[data-testid="varianten"]')?.textContent ?? '';

beforeEach(async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal('fetch', vi.fn(async (e: RequestInfo | URL, i?: RequestInit) => heimPc(e, i)));
  URL.createObjectURL ??= () => 'blob:bild';
  URL.revokeObjectURL ??= () => {};
  localStorage.setItem('kosmo.bridge', `${location.origin}/bruecke`);
  useProject.setState({ doc: new KosmoDoc(), history: new History(), journal: [], revision: 0, activeStoreyId: null, selection: [] });
  useVisRuntime.setState({ aktiverGraphId: null, laeufe: {} });
  useVariantenBestellung.setState({ bestellungen: {} });
  heim = { glb: glb(HAUS), hochachse: null, umriss: true };
  jobs = {};
  ort = document.body.appendChild(document.createElement('div'));
  registriereModellLaden(ladeWirt());
  await ladeMappe();
  graphId = startGraphAnlegen()!;
  await zeige();
});
afterEach(async () => {
  await act(async () => { root?.unmount(); });
  ort.remove();
  registriereModellLaden(null);
  registriereHeimStandpunkte(null);
  registriereSkizzenQuelle(null);
  setzeModellGlb(null);
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('Satz 1: die betroffenen Varianten veralten, die übrigen nicht', () => {
  it('ein frisches Bild gilt, auch nach dem Verschieben eines Knotens und dem Neuladen der Seite', async () => {
    await bestelle('morgen', 'abend');
    expect(alle()).toEqual(['gilt']);
    await act(async () => { useProject.getState().runCommand('vis.nodeSchieben', { graphId, nodeId: knoten('render').id, x: 900, y: 40 }); });
    expect(alle()).toEqual(['gilt']);
    await ladeNeu();
    expect(lies()).toHaveLength(6);
    expect(alle()).toEqual(['gilt']);
  });

  it('das Modell: eine andere Datei, auch mit gleichem Umriss, macht alle alt; die alte zurück gilt wieder', async () => {
    await bestelle('morgen', 'abend');
    heim.glb = glb([1, 0, 0, 0, 2, 0, 0, 0, 2.5]);
    await nochmals();
    expect(alle()).toEqual(['veraltet']);
    expect(text()).toContain('6 veraltet');
    heim.glb = glb(HAUS);
    await nochmals();
    expect(alle()).toEqual(['gilt']);
  });

  it('das Modell: ändert es sich, während gerechnet wird, ist das Bild schon alt, wenn es kommt', async () => {
    await act(async () => { useProject.getState().runCommand('vis.varianten', { nodeId: knoten(VARIANTEN_TYP).id, stimmungen: ['abend'] }); });
    heim.glb = glb([1, 0, 0, 0, 2, 0, 0, 0, 4]);
    await nochmals();
    expect(lies()).toEqual([]);
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(lies()).toHaveLength(3);
    expect(alle()).toEqual(['veraltet']);
  });

  it('das Modell: auch ein gespiegeltes Haus ist ein anderes', async () => {
    await bestelle('abend');
    heim.glb = glb([-1, 0, 0, 0, -2, 0, 0, 0, 3]);
    await nochmals();
    expect(alle()).toEqual(['veraltet']);
  });

  it('die Achse, und erst recht nach dem Neuladen', async () => {
    await bestelle('abend');
    heim.hochachse = 'Z';
    await nochmals();
    expect(alle()).toEqual(['veraltet']);
    await ladeNeu();
    expect(alle()).toEqual(['veraltet']);
    heim.hochachse = 'Y';
    await nochmals();
    expect(alle()).toEqual(['gilt']);
  });

  it('die Kamera: eine andere Brennweite macht alle alt', async () => {
    await bestelle('abend');
    await stelle('kamera', { art: 'auto', richtungen: JSON.stringify(['s', 'sSE', 'nNW']), brennweite: 50 });
    expect(alle()).toEqual(['veraltet']);
  });

  it('die Kamera: nur der verschobene Standpunkt ist alt, ein gelöschter auch', async () => {
    const blick = (name: string, x: number) => ({ id: name, name, position: [x, 1.6, 9], ziel: [0, 1.6, 0], fovGrad: 50 }) as const;
    const setze = (...b: ReturnType<typeof blick>[]) => act(async () => {
      useProject.getState().doc.settings.gespeicherteBlicke = b;
      useProject.setState((z) => ({ revision: z.revision + 1 }));
    });
    await setze(blick('Hof', 0), blick('Garten', 4));
    await stelle(VARIANTEN_TYP, { standpunktQuelle: 'modell', standpunkte: JSON.stringify(['Hof', 'Garten']) });
    await bestelle('abend');
    expect(lies()).toEqual([['Abendstimmung · Hof', 'gilt'], ['Abendstimmung · Garten', 'gilt']]);
    // Die Richtungen der Auto-Kamera gehen mit eigenen Standpunkten nicht hinaus.
    await stelle('kamera', { art: 'auto', richtungen: JSON.stringify(['s']) });
    expect(alle()).toEqual(['gilt']);
    await setze(blick('Hof', 0), blick('Garten', 5));
    expect(lies()).toEqual([['Abendstimmung · Hof', 'gilt'], ['Abendstimmung · Garten', 'veraltet']]);
    await setze(blick('Garten', 4));
    expect(lies()).toEqual([['Abendstimmung · Hof', 'veraltet'], ['Abendstimmung · Garten', 'gilt']]);
  });

  it('die Kamera: eine Richtung mehr oder weniger ändert die übrigen nicht', async () => {
    await bestelle('abend');
    await stelle('kamera', { art: 'auto', richtungen: JSON.stringify(['s', 'e']) });
    expect(alle()).toEqual(['gilt']);
  });

  it('die Stimmung: Himmel gedreht macht alle alt, eine andere Wahl am Knoten keine', async () => {
    await bestelle('morgen', 'abend');
    await stelle('stimmung', { presets: JSON.stringify(['nebel']), preset: 'nebel' });
    expect(alle()).toEqual(['gilt']);
    await stelle('stimmung', { drehung: 90 });
    expect(alle()).toEqual(['veraltet']);
  });

  it('wer neu bestellt, hat wieder den heutigen Stand; was nicht neu bestellt ist, steht nicht mehr da', async () => {
    await bestelle('morgen', 'abend');
    heim.hochachse = 'Z';
    await nochmals();
    await bestelle('abend');
    expect(alle()).toEqual(['gilt']);
  });

  it('der Prompt, wie am Render-Knoten', async () => {
    await bestelle('abend');
    await stelle('prompt', { text: 'Sichtbeton' });
    expect(alle()).toEqual(['veraltet']);
  });

  it('das Formular am Render-Knoten', async () => {
    await bestelle('abend');
    await stelle('render', { formFassade: 'aquarell' });
    expect(alle()).toEqual(['veraltet']);
  });

  it('Rückgängig gibt die Nummer frei: Ein Bild der alten Bestellung kommt nicht unter der neuen zurück', async () => {
    const klick = () => act(async () => { useProject.getState().runCommand('vis.varianten', { nodeId: knoten(VARIANTEN_TYP).id, stimmungen: ['morgen', 'abend'] }); });
    await bestelle('morgen', 'abend');
    await klick();
    await act(async () => { useProject.getState().undo(); });
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    heim.glb = glb([1, 0, 0, 0, 2, 0, 0, 0, 9]);
    await nochmals();
    expect(alle()).toEqual(['veraltet']);
    await klick();
    const letzter = Object.values(jobs).at(-1) as Record<string, unknown>;
    letzter['status'] = 'running';
    delete letzter['result'];
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(lies().map(([b]) => b)).toEqual(['Morgenlicht · Süd', 'Morgenlicht · Südost', 'Morgenlicht · Nordwest']);
    await ladeNeu();
    expect(lies()).toEqual(['Süd', 'Südost', 'Nordwest'].map((r) => [`Morgenlicht · ${r}`, 'gilt']));
  });

  it('nach einer unlesbaren Datei zählt das Modell, das wirklich daliegt', async () => {
    await bestelle('abend');
    await act(async () => { useVariantenBestellung.setState({ bestellungen: {} }); });
    heim.glb = glb([1, 0, 0, 0, 2, 0, 0, 0, 7]);
    await nochmals();
    await act(async () => { setzeModellLadeZustand({ stand: 'fehler', satz: 'unlesbar', datei: 'kaputt.glb' }); });
    await bestelle('abend');
    await nochmals();
    expect(alle()).toEqual(['gilt']);
    heim.glb = glb(HAUS);
    await nochmals();
    expect(alle()).toEqual(['veraltet']);
  });

  it('eine neue Skizze, wenn sie das Bild führt; gemerkt wird die gesendete', async () => {
    let skizzen = [{ name: 'a.png', erzeugt: '2026-12-24T08:00:00', bemerkung: 'heller' }];
    let frei = () => {};
    const gelesen = new Promise<void>((f) => { frei = f; });
    registriereSkizzenQuelle({ liste: async () => { await gelesen; return skizzen; }, bildUrl: (n) => n });
    await act(async () => {
      const { runCommand } = useProject.getState();
      runCommand('vis.nodeSetzen', { graphId, typ: 'skizzeIpad', x: 0, y: 0 });
      runCommand('vis.verbinden', { graphId, from: graph().nodes.at(-1)!.id, fromPort: 'bild', to: knoten('render').id, toPort: 'skizze' });
    });
    // Bestellt, bevor die Liste da ist.
    await act(async () => { useProject.getState().runCommand('vis.varianten', { nodeId: knoten(VARIANTEN_TYP).id, stimmungen: ['abend'] }); });
    frei();
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(lies()).toHaveLength(1);
    expect(alle()).toEqual(['gilt']);
    // Am iPad ist eine neue da, die Ansicht hat sie noch nicht gelesen; das Bestellen liest sie.
    skizzen = [{ name: 'a2.png', erzeugt: '2026-12-24T08:30:00', bemerkung: 'heller' }, ...skizzen];
    await bestelle('abend');
    expect(alle()).toEqual(['gilt']);
    skizzen = [{ name: 'b.png', erzeugt: '2026-12-24T09:00:00', bemerkung: 'dunkler' }, ...skizzen];
    await act(async () => { await aktualisiereSkizzen(); });
    expect(alle()).toEqual(['veraltet']);
    expect(marken('varianten-daumen')).toEqual(['veraltet']);
  });

  it('solange geladen wird, bleibt es dabei; danach zählt das neue Modell, auch eines ohne Umriss', async () => {
    await bestelle('abend');
    await act(async () => { setzeModellLadeZustand({ stand: 'laeuft', datei: 'b.glb', satz: 'wird geholt' }); });
    expect(marken('varianten-daumen')).toEqual([]);
    heim = { glb: glb([9, 0, 0, 0, 2, 0, 0, 0, 3]), hochachse: null, umriss: false };
    await nochmals();
    expect(marken('varianten-daumen')).toEqual(['veraltet']);
    expect(marken('varianten-zelle')).toEqual(['veraltet', 'veraltet', 'veraltet']);
  });
});

describe('Die Anzeige', () => {
  it('steht am Daumen, im Raster, in beiden grossen Ansichten und im Satz des Knotens, erst nach der Änderung', async () => {
    await bestelle('abend');
    expect([...marken('varianten-daumen'), ...marken('varianten-zelle')]).toEqual([]);
    expect(text()).toContain('3 von 3 fertig');
    expect(text()).not.toMatch(/veraltet|unbekannt/);
    heim.hochachse = 'Z';
    await nochmals();
    expect(marken('varianten-daumen')).toEqual(['veraltet']);
    expect(marken('varianten-zelle')).toEqual(['veraltet', 'veraltet', 'veraltet']);
    expect(text()).toContain('3 von 3 fertig, 3 veraltet');
    const klick = (id: string) => act(async () => { (document.querySelector(`[data-testid="${id}"]`) as HTMLElement).click(); });
    await klick('varianten-daumen-bild');
    expect(document.querySelector('[data-testid="varianten-daumen-gross-stand"]')?.textContent).toBe(VARIANTE_STAND_SATZ.veraltet);
    await klick('varianten-zelle-Süd-abend');
    const gross = () => document.querySelector('[data-testid="varianten-raster-gross-stand"]')?.textContent;
    expect(gross()).toBe(VARIANTE_STAND_SATZ.veraltet);
    await act(async () => { await vi.advanceTimersByTimeAsync(200); });
    const worte = [...document.querySelectorAll('img[src^="blob:"]')].map((e) => e.getAttribute('alt'));
    expect(worte).not.toHaveLength(0);
    expect(worte.filter((w) => !w?.includes('veraltet'))).toEqual([]);
    heim.hochachse = 'Y';
    await nochmals();
    expect(gross()).toBeUndefined();
  });
});

describe('Satz 2: ein Bild von vor der Aktualisierung hat einen unbekannten Stand', () => {
  /** So stand die Bestellung vor A1639 am Knoten: ohne `stand`. */
  const vonVorher = (wie: (gruppe: Record<string, unknown>) => void) => (g: VisGraph): VisGraph => {
    const n = g.nodes.find((x) => x.typ === VARIANTEN_TYP)!;
    const b = JSON.parse(String(n.params!['letzteBestellung'])) as { gruppen: Record<string, unknown>[] };
    b.gruppen.forEach(wie);
    n.params!['letzteBestellung'] = JSON.stringify(b);
    return g;
  };

  it.each([
    ['ohne Vermerk', (g: Record<string, unknown>) => { expect(g['stand']).toBeDefined(); delete g['stand']; }],
    ['mit dem Vermerk einer anderen Fassung', (g: Record<string, unknown>) => { (g['stand'] as { v: number }).v = 99; }],
    ['ohne den Standpunkt darin', (g: Record<string, unknown>) => { (g['stand'] as { je: unknown }).je = {}; }],
    ['mit einem unlesbaren Vermerk', (g: Record<string, unknown>) => { g['stand'] = 'x'; }],
  ])('%s: unbekannt, auch wenn sich danach etwas ändert, und bis neu bestellt ist', async (_n, wie) => {
    await bestelle('abend');
    await ladeNeu(vonVorher(wie));
    expect(lies()).toHaveLength(3);
    expect(alle()).toEqual(['unbekannt']);
    expect(marken('varianten-daumen')).toEqual(['Stand unbekannt']);
    expect(text()).toContain('3 mit unbekanntem Stand');
    heim.hochachse = 'Z';
    await nochmals();
    expect(alle()).toEqual(['unbekannt']);
    await bestelle('abend');
    expect(alle()).toEqual(['gilt']);
  });

  it('stand die Skizze beim Bestellen nie fest: unbekannt, solange sonst alles gleich ist', async () => {
    await bestelle('abend');
    await ladeNeu(vonVorher((g) => { (g['stand'] as { skizze: unknown }).skizze = null; }));
    expect(alle()).toEqual(['unbekannt']);
    heim.hochachse = 'Z';
    await nochmals();
    expect(alle()).toEqual(['veraltet']);
  });

  it('ohne Modell lässt es sich ebenfalls nicht sagen', async () => {
    await bestelle('abend');
    const haus = heim.glb;
    heim.glb = null;
    await nochmals();
    expect(alle()).toEqual(['unbekannt']);
    heim.glb = haus;
    await nochmals();
    expect(alle()).toEqual(['gilt']);
  });
});

describe('Satz 3: ein angenommenes Bild behält Urteil und Platz', () => {
  it('nach der Änderung und nach dem Neuladen', async () => {
    await bestelle('morgen', 'abend');
    const id = knoten(VARIANTEN_TYP).id;
    const b = useVariantenBestellung.getState().bestellungen[id]!;
    await act(async () => { varianteWaehlen(graphId, id, zellenSchluessel(b.nr, { standpunkt: 'Südost', stimmung: 'abend', entwurf: b.gruppen[1]!.entwurf })); });
    const bild = () => ({
      gewaehlt: ort.querySelector('[data-testid="varianten-daumen-bild"]')?.getAttribute('data-gewaehlt'),
      index: ort.querySelector('[data-testid="varianten-daumen"]')?.getAttribute('data-index'),
      zahl: ort.querySelector('[data-testid="varianten-daumen-zahl"]')?.textContent,
      zeile: /Gewählt:.*\.png/.exec(variantenStandText(graphId, id))?.[0],
      raster: [...ort.querySelectorAll('[data-testid^="varianten-zelle-"][data-urteil]')].map((e) => [e.getAttribute('data-testid'), e.getAttribute('data-urteil')]),
    });
    const vorher = bild();
    expect(vorher).toMatchObject({ gewaehlt: 'ja', index: '4', zahl: '5 von 6 · gewählt' });
    expect(vorher.raster).toHaveLength(6);
    expect(new Set(vorher.raster.map(([, u]) => u)).size).toBe(2);
    heim.hochachse = 'Z';
    await nochmals();
    expect(alle()).toEqual(['veraltet']);
    expect(bild()).toEqual(vorher);
    expect(/Gewählt:.*/.exec(variantenStandText(graphId, id))?.[0]).toContain('veraltet');
    await ladeNeu();
    expect(alle()).toEqual(['veraltet']);
    expect(bild()).toEqual(vorher);
  });
});
