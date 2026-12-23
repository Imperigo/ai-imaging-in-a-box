// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CommandError, History, KosmoDoc, VARIANTEN_TYP, VORSCHAU_ABSAGE, setzeModellGlb, type VisGraph } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { useVisRuntime } from '../../kosmo-orbit/src/modules/vis/vis-runtime';
import { BILDWEG_OFFEN, sendeGraphRenderAuftrag } from '../../kosmo-orbit/src/modules/vis/vis-jobs';
import { gueteAmKnoten } from '../../kosmo-orbit/src/modules/vis/guete';
import { huellboxAlsNetz } from '../src/mappe';

/**
 * A1631 Runde 2: Die Ebenen standen unter den Bildwünschen, die «heute nicht bestellbar» seien, dabei bestellt
 * «Grundlage rendern» sie. Und an einem Varianten-Knoten mit alter «Vorschau» riet der Satz zu «Voll», ohne dass es
 * dort einen Schalter gibt. Die Mappe ist gebaut wie in `grundlage-voller-auftrag.test.ts`.
 */

function glb(): ArrayBuffer {
  const js = new TextEncoder().encode(JSON.stringify({ asset: { version: '2.0' } }).padEnd(28, ' '));
  const buf = new ArrayBuffer(12 + 8 + js.length);
  const dv = new DataView(buf);
  dv.setUint32(0, 0x46546c67, true);
  dv.setUint32(4, 2, true);
  dv.setUint32(8, buf.byteLength, true);
  dv.setUint32(12, js.length, true);
  dv.setUint32(16, 0x4e4f534a, true);
  new Uint8Array(buf, 20).set(js);
  return buf;
}

let gesendet: Record<string, unknown> | null = null;

beforeEach(() => {
  gesendet = null;
  history.replaceState(null, '', '/knoten/?ordner=Probemappe');
  localStorage.setItem('kosmo.bridge', `${location.origin}/bruecke`);
  useProject.setState({ doc: new KosmoDoc(), history: new History(), journal: [], revision: 0, activeStoreyId: null, selection: [] });
  useVisRuntime.setState({ aktiverGraphId: null, aufnahmen: {}, gespeicherteAnsichten: {}, reviewPins: {}, laeufe: {} });
  setzeModellGlb(glb());
  const { doc } = useProject.getState();
  const geschoss = { id: 'st-probe', kind: 'storey', name: 'Mappe', index: 0, elevation: 0, height: 3000, cutHeight: 1100 };
  const huelle = { id: 'fm-probe', kind: 'freemesh', storeyId: geschoss.id, name: 'Hüllbox', ...huellboxAlsNetz([[0, 0, 0], [8, 5, 3]]) };
  doc.apply([
    { id: geschoss.id, before: null, after: geschoss as never },
    { id: huelle.id, before: null, after: huelle as never },
  ]);
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    if (String(url).endsWith('/bruecke/jobs')) {
      gesendet = JSON.parse(String((init!.body as FormData).get('scene')));
      return {
        ok: true,
        json: async () => ({ job_id: 'vis-1792688229-591d59', status: 'awaiting_approval', scene: 's.json', created_at: '2026-10-22T08:00:00Z', idle_window_only: true }),
      };
    }
    return { ok: true, json: async () => ({}) };
  });
});

afterEach(() => {
  setzeModellGlb(null);
  vi.unstubAllGlobals();
});

function graph(): { graphId: string; renderId: string } {
  const { runCommand, doc } = useProject.getState();
  const graphId = (runCommand('vis.graphErstellen', { name: 'Demo Haus am Hang' }).patches[0] as { id: string }).id;
  const setze = (typ: string, params?: Record<string, string>) => {
    runCommand('vis.nodeSetzen', { graphId, typ, x: 0, y: 0, ...(params ? { params } : {}) });
    return doc.get<VisGraph>(graphId)!.nodes.at(-1)!.id;
  };
  const modell = setze('modell');
  const renderId = setze('render');
  runCommand('vis.verbinden', { graphId, from: modell, fromPort: 'szene', to: renderId, toPort: 'szene' });
  const p = setze('prompt', { text: 'Haus am Hang, Sichtbeton' });
  runCommand('vis.verbinden', { graphId, from: p, fromPort: 'prompt', to: renderId, toPort: 'prompt' });
  return { graphId, renderId };
}

describe('A1631 · was bestellbar ist, steht nicht unter den offenen Wünschen', () => {
  it('«Grundlage rendern» bestellt alle Ebenen', async () => {
    const { graphId, renderId } = graph();
    sendeGraphRenderAuftrag(graphId, renderId, undefined, { stufe: 'grundlage' });
    await vi.waitFor(() => expect(gesendet).not.toBeNull());
    expect((gesendet as unknown as { render: { passes?: unknown } }).render.passes).toBe('alle');
    expect(BILDWEG_OFFEN.map((o) => o.was).join(' ')).not.toMatch(/Ebene/);
  });
});

describe('A1631 · alte «Vorschau» an einem Varianten-Knoten', () => {
  it('die Absage nennt den Weg, den es dort gibt, und der Weg führt zu «Voll»', () => {
    const { graphId, renderId } = graph();
    const { doc, runCommand } = useProject.getState();
    const neu = () => {
      runCommand('vis.nodeSetzen', { graphId, typ: VARIANTEN_TYP, x: 400, y: 0 });
      const id = doc.get<VisGraph>(graphId)!.nodes.at(-1)!.id;
      runCommand('vis.verbinden', { graphId, from: renderId, fromPort: 'bild', to: id, toPort: 'render' });
      return id;
    };
    const alt = neu();
    const vorher = doc.get<VisGraph>(graphId)!;
    const mitAlterWahl = { ...vorher, nodes: vorher.nodes.map((n) => (n.id === alt ? { ...n, params: { ...n.params, guete: 'vorschau' } } : n)) };
    doc.apply([{ id: graphId, before: vorher, after: mitAlterWahl } as never]);
    const bestelle = (nodeId: string) => runCommand('vis.varianten', { nodeId, stimmungen: ['mittag'] });
    expect(() => bestelle(alt)).toThrow(CommandError);
    expect(() => bestelle(alt)).toThrow(`${VORSCHAU_ABSAGE} Dieser Varianten-Knoten hat keinen Schalter dafür: Bitte einen neuen Varianten-Knoten setzen`);
    // Der genannte Weg: Ein neuer Knoten trägt keine Vorschau und bestellt.
    const frisch = neu();
    expect(gueteAmKnoten(doc.get<VisGraph>(graphId)!.nodes.find((n) => n.id === frisch)!.params, 'variante')).toBe('voll');
    expect(() => bestelle(frisch)).not.toThrow();
  });
});
