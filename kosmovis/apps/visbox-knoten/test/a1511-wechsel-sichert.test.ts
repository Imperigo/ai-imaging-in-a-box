// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { History, KosmoDoc, type VisGraph } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import {
  graphDerNeuenMappe,
  holeNeuenGraph,
  leseGesichertenGraph,
  legeGraphen,
  merkeNeuenGraph,
  renderGraphen,
  sichereBeiAenderung,
  sichereVorDemWechsel,
  sicherWeg,
  setzeGraphMappe,
  WECHSEL_HOECHSTENS_MS,
} from '../src/graph-sichern';
import { registriereMappenWechsel, verfolge, type LadeStand } from '../src/mappe';

/**
 * A1511 «Wechsel sichert zuerst»: Vor dem Wechsel geht alles Offene an den Platz der bisherigen Mappe,
 * und scheitert das, sagt es `sichereVorDemWechsel`, statt still zu tauschen.
 */
const GRAPH: VisGraph = { id: 'visgraph_probe', kind: 'visgraph', name: 'eins', nodes: [], edges: [] } as VisGraph;
const json = (wert: unknown, status = 200) => new Response(JSON.stringify(wert), { status });

function aendere(name: string): void {
  const { doc } = useProject.getState();
  const alt = doc.get(GRAPH.id) as VisGraph;
  doc.apply([{ id: GRAPH.id, before: alt, after: { ...alt, name } }]);
  useProject.setState((s) => ({ revision: s.revision + 1 }));
}

beforeEach(() => {
  vi.useFakeTimers();
  useProject.setState({ doc: new KosmoDoc(), history: new History(), revision: 0 } as never);
});
afterEach(() => {
  vi.useRealTimers();
  setzeGraphMappe(null);
});

async function gelesen(): Promise<void> {
  await leseGesichertenGraph((async () => json({ graphen: [GRAPH], mappe: 'Umbau', stand: 's1', platz: 'p1' })) as typeof fetch, '');
}

describe('A1511 · Wechsel sichert zuerst', () => {
  it('sichert mit dem Platz der gelesenen Mappe', async () => {
    await gelesen();
    expect(sicherWeg()).toBe('./graph?mappe=Umbau&stand=s1&platz=p1');
  });

  it('schickt vor dem Wechsel sofort, auch was während eines offenen Aufrufs dazukommt', async () => {
    await gelesen();
    const gesendet: string[] = [];
    let fertig: (r: Response) => void = () => {};
    const ab = sichereBeiAenderung((rumpf) => {
      gesendet.push(rumpf);
      return new Promise<Response>((f) => (fertig = f));
    });
    aendere('zwei');
    let durch = false;
    const wechsel = sichereVorDemWechsel().then(() => (durch = true));
    await vi.advanceTimersByTimeAsync(0);
    expect(gesendet).toHaveLength(1); // ohne die Sekunde abzuwarten
    aendere('drei');
    fertig(json({ stand: 's2' }));
    await vi.advanceTimersByTimeAsync(0);
    expect(gesendet).toHaveLength(2);
    expect(gesendet[1]).toContain('drei');
    expect(durch).toBe(false);
    fertig(json({ stand: 's3' }));
    await wechsel;
    expect(durch).toBe(true);
    ab();
  });

  it('wirft mit dem Grund, wenn der Heim-PC abweist, und nach der Frist, wenn er schweigt', async () => {
    await gelesen();
    let ab = sichereBeiAenderung(async () => json({ fehler: 'Platte voll.' }, 409));
    aendere('zwei');
    await expect(sichereVorDemWechsel()).rejects.toThrow('Platte voll.');
    ab();
    ab = sichereBeiAenderung(() => new Promise<Response>(() => {}));
    aendere('drei');
    const wirft = expect(sichereVorDemWechsel()).rejects.toThrow('antwortet nicht');
    await vi.advanceTimersByTimeAsync(WECHSEL_HOECHSTENS_MS);
    await wirft;
    ab();
  });

  it('gab es vorher keine Mappe, bleibt der Graph, wenn die neue keinen hat, sonst gilt ihrer', async () => {
    legeGraphen([GRAPH]);
    merkeNeuenGraph({ sicht: { mappe: 'haus' }, graphen: [], gelesen: true }, true);
    await graphDerNeuenMappe();
    expect(renderGraphen().map((g) => g.id)).toEqual([GRAPH.id]);
    const fremd = { ...GRAPH, id: 'visgraph_fremd' };
    merkeNeuenGraph({ sicht: { mappe: 'haus' }, graphen: [fremd], gelesen: true }, true);
    await graphDerNeuenMappe();
    expect(renderGraphen().map((g) => g.id)).toEqual(['visgraph_fremd']);
  });

  it('holt den neuen Graph nicht, wenn er sich nicht legen lässt, und ändert dabei nichts', async () => {
    legeGraphen([GRAPH]);
    const kaputt = (async () => json({ graphen: [{ ...GRAPH, id: 'x', nodes: [null] }] })) as typeof fetch;
    await expect(holeNeuenGraph(kaputt)).rejects.toThrow('nicht lesen');
    expect(renderGraphen().map((g) => g.id)).toEqual([GRAPH.id]);
  });
});

describe('A1511 · eine gleichnamige Mappe an anderem Ort', () => {
  it('ist eine andere: ihr Graph kommt, obwohl der Name gleich bleibt', async () => {
    vi.useRealTimers();
    const wechsel = vi.fn(async () => 1);
    registriereMappenWechsel(wechsel);
    let ort = 'eins';
    vi.stubGlobal('fetch', async (url: string) =>
      String(url).startsWith('./mappe')
        ? json({ name: 'Umbau', mappe: 'Umbau', ort, glb: false, huellbox_m: null, hochachse: null, grund: '', huellbox_vermerk: '' })
        : json({ graphen: [], mappe: 'Umbau' }),
    );
    const stand: LadeStand = { kennung: 'k', stand: 'geladen', datei: 'a.glb', satz: 'geladen', schritt: null, seit_s: 1, mappe: 'Umbau' };
    try {
      await verfolge(stand, () => {});
      wechsel.mockClear();
      await verfolge(stand, () => {});
      expect(wechsel).not.toHaveBeenCalled(); // derselbe Ort: der Graph bleibt
      ort = 'zwei';
      await verfolge(stand, () => {});
      expect(wechsel).toHaveBeenCalledTimes(1);
    } finally {
      registriereMappenWechsel(null);
      vi.unstubAllGlobals();
    }
  });
});
