// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { evaluiereGraph, type VisGraph } from '@kosmo/kernel';
import { NodeCanvas } from '../../kosmo-orbit/src/modules/vis/NodeCanvas';
import { memoKey, useVisRuntime, type NodeLauf } from '../../kosmo-orbit/src/modules/vis/vis-runtime';
import { useProject } from '../../kosmo-orbit/src/state/project-store';

/**
 * A1657 «Ebenen lassen sich öffnen»: Unter dem Bild am Render-Knoten steht je vorhandene Ebene ein Eintrag, der sie
 * öffnet und im Original sichert. Fehlt eine oder ist sie älter als das Bild, steht das da. Der Weg ist der des
 * Produkts: echte Knotenansicht, Antworten in der Form des Vertrags (`e124-render-result.json`). Namen erfunden.
 */
class StubResizeObserver {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
(globalThis as unknown as { ResizeObserver: typeof StubResizeObserver }).ResizeObserver = StubResizeObserver;
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Roh = Record<string, unknown>;
const MUSTER = JSON.parse(
  readFileSync(
    path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../packages/kosmo-contracts/test/fixtures/e124-render-result.json'),
    'utf8',
  ),
) as Roh & { ebenen: Roh[]; qa_je_kamera: Roh[] };
const GL = 'gl-74896f0a1b2c3d4e';
const ANDERE = 'gl-0000000000000001';
const BILD = 'vis-1790000200-bbbbbb';
const FRUEHER = 'vis-1790000100-aaaaaa';

let root: Root | null = null;
let container: HTMLDivElement;
let graphId = '';
let nodeId = '';
let auftraege: Record<string, Roh | number>;
let gefragt: string[] = [];

/** Ein Ergebnis mit den genannten Ebenen; `null` als Datei heisst bestellt, aber nicht geliefert. */
function ergebnis(arten: string[], grundlage: string | null = GL, mehr: Roh = {}): Roh {
  return {
    ...MUSTER,
    ebenen: MUSTER.ebenen.filter((e) => arten.includes(String(e['art']))),
    ...(grundlage ? { grundlage: { id: grundlage, wiederverwendet: false } } : {}),
    ...mehr,
  };
}

beforeEach(() => {
  auftraege = {};
  gefragt = [];
  vi.stubGlobal('fetch', async (url: unknown) => {
    const weg = String(url).split('/jobs')[1] ?? '';
    gefragt.push(weg);
    const [, id = '', art] = weg.split('/');
    if (art === 'artifacts') return { ok: true, status: 200, blob: async () => new Blob([weg]) } as Response;
    const r = auftraege[id] ?? 404;
    if (typeof r === 'number') return { ok: false, status: r, json: async () => ({}) } as Response;
    return {
      ok: true,
      status: 200,
      json: async () => ({ job_id: id, status: 'done', scene: 's.json', created_at: '2026-12-24T08:00:00Z', result: { ...r, job_id: id } }),
    } as Response;
  });
  URL.createObjectURL = () => 'blob:probe';
  URL.revokeObjectURL = () => undefined;
  const { runCommand, doc } = useProject.getState();
  graphId = (runCommand('vis.graphErstellen', { name: `A1657-${Math.random()}` }).patches[0] as { id: string }).id;
  runCommand('vis.nodeSetzen', { graphId, typ: 'modell', x: 0, y: 0 });
  const modell = doc.get<VisGraph>(graphId)!.nodes.at(-1)!.id;
  runCommand('vis.nodeSetzen', { graphId, typ: 'render', x: 300, y: 0 });
  nodeId = doc.get<VisGraph>(graphId)!.nodes.at(-1)!.id;
  runCommand('vis.verbinden', { graphId, from: modell, fromPort: 'szene', to: nodeId, toPort: 'szene' });
  useVisRuntime.setState({ laeufe: {}, verlauf: {} });
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  container?.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const memo = () => {
  const { doc } = useProject.getState();
  return memoKey(evaluiereGraph(doc, doc.get<VisGraph>(graphId)!).renderAuftraege.get(nodeId)!);
};
const lauf = (jobId: string, mehr: Partial<NodeLauf> = {}): NodeLauf =>
  ({ status: 'fertig', jobId, bild: 'Suedost.png', graphId, memoKey: memo(), ...mehr }) as NodeLauf;
const params = () => useProject.getState().doc.get<VisGraph>(graphId)!.nodes.find((n) => n.id === nodeId)!.params ?? {};
const q = (id: string) => document.querySelector<HTMLElement>(`[data-testid="${id}"]`);
const ruhe = () => act(async () => void (await new Promise((r) => setTimeout(r, 20))));
/** Was zu lesen ist, ohne die verborgenen Sätze der Kurzhilfen. */
function zeile(): string {
  const k = q('render-ebenen')?.cloneNode(true) as HTMLElement | undefined;
  k?.querySelectorAll('.k-nur-sr').forEach((e) => e.remove());
  return k?.textContent ?? '';
}
async function zeige(l: NodeLauf, frueher: NodeLauf[] = []): Promise<void> {
  useVisRuntime.setState({ laeufe: { [nodeId]: l }, verlauf: { [nodeId]: frueher } });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root!.render(<NodeCanvas graphId={graphId} />));
  await ruhe();
}
const klick = async (id: string) => {
  act(() => q(id)!.click());
  await ruhe();
};

describe('A1657: je Ebene ein Eintrag, der sie zeigt und sichert', () => {
  it.each([
    ['tiefe', 'Tiefe', 'Hell ist nah, dunkel ist fern: 6 bis 27.7 m von der Kamera. Der Hintergrund ist schwarz.'],
    ['material-id', 'Materialflächen', 'Jedes Material hat eine eigene Farbe, der Hintergrund ist schwarz. So wählst du im Bildprogramm eine Fläche aus.'],
  ])('«%s» öffnet gross und sichert die Datei des Auftrags', async (art, name, satz) => {
    auftraege[BILD] = ergebnis(['schoenbild', 'tiefe', 'material-id']);
    await zeige(lauf(BILD));
    expect(zeile()).toBe('Tiefe · Materialflächen');
    await klick(`render-ebene-${art}`);
    expect(q('render-ebene-gross')!.getAttribute('aria-label')).toBe(name);
    expect(q('render-ebene-satz')!.textContent).toBe(satz);
    const gesichert: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      gesichert.push(this.download);
    });
    gefragt = [];
    await klick('render-ebene-exportieren');
    expect(gefragt).toEqual([`/${BILD}/artifacts/Suedost__${art}.png`]);
    expect(gesichert).toHaveLength(1);
    expect(gesichert[0]).toMatch(new RegExp(`-${name}-Suedost__${art}\\.png$`));
  });

  it('Escape schliesst die grosse Ansicht und nur sie', async () => {
    auftraege[BILD] = ergebnis(['tiefe', 'material-id']);
    await zeige(lauf(BILD));
    await klick('render-ebene-tiefe');
    act(() => void q('render-ebene-exportieren')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
    expect(q('render-ebene-gross')).toBeNull();
    expect(zeile()).toBe('Tiefe · Materialflächen');
  });

  it('gilt für die Kamera des gezeigten Bildes, auch wenn der Bildname sie nicht nennt', async () => {
    auftraege[BILD] = ergebnis(['tiefe'], GL, { images: ['bild-0.png', 'bild-1.png'] });
    await zeige(lauf(BILD, { bild: 'bild-1.png' }));
    await klick('render-ebene-tiefe');
    expect(gefragt).toContain(`/${BILD}/artifacts/Suedwest__tiefe.png`);
    expect(gefragt).not.toContain(`/${BILD}/artifacts/Suedost__tiefe.png`);
  });

  it('das Bild gibt die Zeile ab, der Knoten wächst nicht', async () => {
    auftraege[BILD] = ergebnis(['tiefe', 'material-id']);
    await zeige(lauf(BILD));
    expect(parseInt(q('render-hauptbild')!.style.height) + parseInt(q('render-ebenen')!.style.height)).toBe(110);
  });

  it('solange keine Antwort da ist, steht keine Zeile da, und das Bild behält seine Höhe', async () => {
    vi.stubGlobal('fetch', () => new Promise(() => undefined));
    await zeige(lauf(BILD));
    expect(q('render-ebenen')).toBeNull();
    expect(q('render-hauptbild')!.style.height).toBe('110px');
  });
});

describe('A1657: was fehlt oder älter ist, steht da', () => {
  it('fehlt eine Ebene, steht ihr Name unter «Fehlt», ohne Knopf und mit dem Weg', async () => {
    auftraege[BILD] = ergebnis(['tiefe'], null);
    await zeige(lauf(BILD));
    expect(zeile()).toBe('Tiefe · Fehlt: Materialflächen');
    expect(q('render-ebene-material-id')).toBeNull();
    expect(q('render-ebenen')!.textContent).toContain('Materialflächen fehlen zu diesem Bild. «Grundlage rendern» rechnet beide Ebenen.');
  });

  it('bestellt, aber nicht geliefert: der Satz sagt es, und der rohe Grund mit seinem Pfad erscheint nicht', async () => {
    const pfad = '/srv/ablage/geheim/depth.png';
    const fehlt = { kamera: 'Suedost', art: 'tiefe', datei: null, bedeutung: null, grund: `Fehler an ${pfad}` };
    auftraege[BILD] = ergebnis([], null, { ebenen: [fehlt] });
    await zeige(lauf(BILD));
    expect(zeile()).toBe('Fehlt: Tiefe · Materialflächen');
    expect(document.body.textContent).toContain('Tiefe fehlt zu diesem Bild: bestellt, aber nicht geliefert.');
    expect(document.body.innerHTML).not.toContain(pfad);
  });

  it('die Variante zeigt die Ebenen des früheren Laufs derselben Grundlage als «Älter» und sagt es auch gross', async () => {
    auftraege[BILD] = ergebnis(['schoenbild']);
    auftraege[FRUEHER] = ergebnis(['schoenbild', 'tiefe', 'material-id']);
    await zeige(lauf(BILD), [lauf(FRUEHER)]);
    expect(zeile()).toBe('Älter: Tiefe · Materialflächen');
    await klick('render-ebene-tiefe');
    expect(q('render-ebene-satz')!.textContent).toContain('Älter als das Bild: aus dem früheren Lauf derselben Grundlage.');
    expect(gefragt).toContain(`/${FRUEHER}/artifacts/Suedost__tiefe.png`);
  });

  it('eine Ebene von einer anderen Grundlage gehört nicht zum Bild und wird nicht angeboten', async () => {
    auftraege[BILD] = ergebnis(['schoenbild']);
    auftraege[FRUEHER] = ergebnis(['tiefe', 'material-id'], ANDERE);
    await zeige(lauf(BILD), [lauf(FRUEHER)]);
    expect(zeile()).toBe('Fehlt: Tiefe · Materialflächen');
  });

  it('ist der Rechner nicht erreichbar, steht nicht «Fehlt» da; «nochmals» fragt erneut', async () => {
    auftraege[BILD] = 503;
    await zeige(lauf(BILD));
    expect(zeile()).toBe('Ebenen nicht erreichbar · nochmals');
    auftraege[BILD] = ergebnis(['tiefe', 'material-id']);
    await klick('render-ebenen-nochmals');
    expect(zeile()).toBe('Tiefe · Materialflächen');
  });

  it('ist der frühere Auftrag aufgeräumt, fehlen die Ebenen; antwortet er nicht, ist es offen', async () => {
    auftraege[BILD] = ergebnis(['schoenbild']);
    await zeige(lauf(BILD), [lauf(FRUEHER)]);
    expect(zeile()).toBe('Fehlt: Tiefe · Materialflächen');
    act(() => root!.unmount());
    auftraege[FRUEHER] = 503;
    await zeige(lauf(BILD), [lauf(FRUEHER)]);
    expect(zeile()).toBe('Ebenen nicht erreichbar · nochmals');
  });
});

describe('A1657: nach dem Neuladen', () => {
  it('der Auftrag, der die Ebenen brachte, steht am Knoten, ohne Rückgängig-Schritt', async () => {
    vi.useFakeTimers();
    auftraege[FRUEHER] = ergebnis(['schoenbild', 'tiefe', 'material-id']);
    const l = lauf(FRUEHER, { status: 'gesendet', gestartetUm: Date.now(), stufe: 'grundlage' });
    useVisRuntime.setState({ laeufe: { [nodeId]: l } });
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    act(() => root!.render(<NodeCanvas graphId={graphId} />));
    await act(async () => void (await vi.advanceTimersByTimeAsync(6000)));
    expect(JSON.parse(String(params()['ebenenLauf']))).toEqual({ [GL]: FRUEHER });
  });

  it('ohne Verlauf findet der Knoten sie über die gemerkte Kennung', async () => {
    auftraege[BILD] = ergebnis(['schoenbild']);
    auftraege[FRUEHER] = ergebnis(['tiefe', 'material-id']);
    useProject.getState().runCommand('vis.nodeParametrieren', { graphId, nodeId, params: { ebenenLauf: JSON.stringify({ [GL]: FRUEHER }) } });
    await zeige(lauf(BILD));
    expect(zeile()).toBe('Älter: Tiefe · Materialflächen');
  });

  it.each(['../../api/projekt', 'vis-1790000100-aaaaaa/approve', '{', '[1]'])('eine fremde Mappe lenkt die Anfrage nicht um: %s', async (fremd) => {
    auftraege[BILD] = ergebnis(['schoenbild']);
    const wert = fremd.length > 3 ? JSON.stringify({ [GL]: fremd }) : fremd;
    useProject.getState().runCommand('vis.nodeParametrieren', { graphId, nodeId, params: { ebenenLauf: wert } });
    await zeige(lauf(BILD));
    expect(zeile()).toBe('Fehlt: Tiefe · Materialflächen');
    expect(gefragt.filter((w) => !w.includes('/artifacts/') && w !== `/${BILD}`)).toEqual([]);
  });
});
