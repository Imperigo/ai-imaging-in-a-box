// @vitest-environment jsdom
import { act, createElement } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { evaluiereGraph, type VisGraph } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { NodeCanvas } from '../../kosmo-orbit/src/modules/vis/NodeCanvas';
import { modellLadeStand, modellLadenWirt, rechnetMitZOben, registriereModellLaden, setzeHochachse } from '../../kosmo-orbit/src/modules/vis/modell-laden';
import { ModellVorschau3d } from '../../kosmo-orbit/src/modules/vis/modell-vorschau-3d';
import { registriereStandpunkteAbfrage, standpunkteFuer } from '../../kosmo-orbit/src/modules/vis/heim-standpunkte';
import { modellStand } from '../../kosmo-orbit/src/modules/vis/grundlage';
import { postRenderJob } from '../../kosmo-orbit/src/modules/vis/vis-jobs';
import { giltNoch, memoKey, useVisRuntime } from '../../kosmo-orbit/src/modules/vis/vis-runtime';
import { ladeMappe, ladeWirt, standpunkteAbfrageDerMappe } from '../src/mappe';

/**
 * A1617: Die Knotenansicht rechnet mit der Hochachse, die der Architekt angegeben hat. Hier, was nur im
 * Browser geschieht: «veraltet», Vorschau und der Abdruck an der Wahl. Server und Bild prüft
 * `tests/test_a1617_achse_im_knoten.py`.
 */
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const RENDER = { faithful: true, samples: 64, prompt: 'Haus am Hang' };
const SKIZZE = { ...RENDER, skizze: { name: 'blick' } };
/** Der Schlüssel, wie ihn jede Fassung vor A1617 schrieb. */
const VORHER = 'true|64|ki|kein-preset|Haus am Hang';
const y = { jetzt: 'Y', zuerst: 'Y' } as const;
const z = { jetzt: 'Z', zuerst: 'Z' } as const;
const vonZnachY = { jetzt: 'Y', zuerst: 'Z' } as const;
const vonYnachZ = { jetzt: 'Z', zuerst: 'Y' } as const;

describe('Wann ein Bild «veraltet» ist', () => {
  it('mit Y oben, auch ohne Angabe, bleibt der Schlüssel Zeichen für Zeichen der alte', () => {
    setzeHochachse(y);
    expect(memoKey(RENDER)).toBe(VORHER);
    expect(giltNoch(VORHER, RENDER)).toBe(true);
    expect(giltNoch(VORHER, SKIZZE)).toBe(true);
  });

  it('nach dem Aktualisieren gilt ein Skizzenbild einer Mappe mit Z oben weiter', () => {
    setzeHochachse(z);
    expect(giltNoch(VORHER, SKIZZE)).toBe(true);
  });

  it('ein anderes Bild von vorher war mit Y gerechnet und gilt bei Z oben nicht', () => {
    setzeHochachse(z);
    expect(giltNoch(VORHER, RENDER)).toBe(false);
  });

  it('wechselt die Achse danach, ist auch das Skizzenbild von vorher veraltet, und zurück gilt es wieder', () => {
    setzeHochachse(vonZnachY);
    expect(giltNoch(VORHER, SKIZZE)).toBe(false);
    setzeHochachse(vonYnachZ);
    expect(giltNoch(VORHER, SKIZZE)).toBe(false);
    setzeHochachse(z);
    expect(giltNoch(VORHER, SKIZZE)).toBe(true);
  });

  it.each([['Render', RENDER], ['Skizze', SKIZZE]])('ein neues Bild gilt, bis die Achse wechselt (%s)', (_n, a) => {
    for (const [vor, nach] of [[y, vonYnachZ], [z, vonZnachY]] as const) {
      setzeHochachse(vor);
      const schluessel = memoKey(a);
      expect(giltNoch(schluessel, a)).toBe(true);
      setzeHochachse(nach);
      expect(giltNoch(schluessel, a)).toBe(false);
      expect(giltNoch(memoKey(a), a)).toBe(true);
    }
  });

  it('eine andere Änderung macht das Bild wie bisher veraltet', () => {
    for (const achse of [y, z]) {
      setzeHochachse(achse);
      expect(giltNoch(memoKey(RENDER), { ...RENDER, prompt: 'anders' })).toBe(false);
    }
  });
});

describe('Am Render-Knoten', () => {
  it('steht «veraltet» nach dem Wechsel und nicht vorher', async () => {
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })));
    setzeHochachse(y);
    const { runCommand, doc } = useProject.getState();
    const graphId = (runCommand('vis.graphErstellen', { name: 'Achse' }).patches[0] as { id: string }).id;
    runCommand('vis.nodeSetzen', { graphId, typ: 'render', x: 40, y: 20 });
    const graph = doc.get<VisGraph>(graphId)!;
    const nodeId = graph.nodes.at(-1)!.id;
    const alt = memoKey(evaluiereGraph(doc, graph).renderAuftraege.get(nodeId)!);
    expect(alt).not.toContain('oben');
    useVisRuntime.setState({
      laeufe: { [nodeId]: { status: 'fertig', jobId: 'vis-1-aaaaaa', memoKey: alt, bild: 'blob:a' } as never },
    });
    const ort = document.body.appendChild(document.createElement('div'));
    const root = createRoot(ort);
    const text = () => ort.querySelector('[data-testid="vis-node-render"]')?.textContent ?? '';
    await act(async () => { root.render(createElement(NodeCanvas, { graphId })); });
    expect(text()).toContain('fertig');
    expect(text()).not.toContain('veraltet');
    // So setzt es der Wirt: die Achse, dann zählt er die Revision hoch (`ladeMappe`).
    await act(async () => {
      setzeHochachse(vonYnachZ);
      useProject.setState((s) => ({ revision: s.revision + 1 }));
    });
    expect(text()).toContain('veraltet');
    await act(async () => { root.unmount(); });
    ort.remove();
    vi.unstubAllGlobals();
  });
});

describe('Die Vorschau', () => {
  it('lädt mit der Achse der Mappe und nach dem Wechsel neu', async () => {
    const geladen: unknown[][] = [];
    const nichts = () => undefined;
    const fenster = {
      ladeGlb: async (...a: unknown[]) => void geladen.push(a.slice(1)),
      ansicht: () => ({ position: [1, 2, 3], target: [0, 0, 0], near: 0.1, far: 100 }),
      blickvorschau: () => null, setzeKameras: nichts, setzeGroesse: nichts, setzePixeldichte: nichts, zoome: nichts,
      rahmen: nichts, setzeAnsicht: nichts, pausiere: nichts, fortsetzen: nichts, zeichne: nichts, dispose: nichts,
    };
    const ladeKern = async () => ({ erzeugeModellVorschau3d: () => fenster, pixeldichte: () => 1 }) as never;
    const glb = () => new ArrayBuffer(8);
    setzeHochachse(y);
    const ort = document.body.appendChild(document.createElement('div'));
    const root = createRoot(ort);
    const ruhig = () => act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    await act(async () => { root.render(createElement(ModellVorschau3d, { glb, breite: 248, hoehe: 140, ladeKern })); });
    await ruhig();
    expect(geladen).toEqual([[]]);
    await act(async () => { setzeHochachse(vonYnachZ); });
    await ruhig();
    expect(geladen).toEqual([[], [true]]);
    await act(async () => { root.unmount(); });
    ort.remove();
  });
});

describe('Die Wahl im Knoten', () => {
  const abdruck = { art: 'sha256', groesse_byte: 8, summe: 'ab' };
  let achse: string | null;
  let rufe: string[];
  let bestellt: Record<string, unknown> | null;
  let absage: string | null;

  beforeEach(async () => {
    achse = null;
    rufe = [];
    bestellt = null;
    absage = null;
    vi.stubGlobal('fetch', vi.fn(async (e: RequestInfo | URL, i?: RequestInit) => {
      const weg = String(e);
      rufe.push(weg);
      if (weg.startsWith('../api/einstellungen')) {
        bestellt = JSON.parse(String(i?.body)) as Record<string, unknown>;
        if (absage) return new Response(JSON.stringify({ fehler: absage }), { status: 409 });
        achse = (bestellt['einstellungen'] as { up_axis: string }).up_axis;
        return new Response('{}');
      }
      if (weg.startsWith('./modell.glb')) return new Response(new ArrayBuffer(8));
      return new Response(JSON.stringify({
        ort: 'ort-a', name: 'haus', mappe: 'haus', glb: true, grund: '', huellbox_vermerk: '', herkunft: 'glb', bauteile: 1,
        fassung: 1, huellbox_m: achse === 'Z' ? [[0, 0, 0], [12, 9, 15]] : [[0, 0, 0], [12, 15, 9]], hochachse: achse,
        hochachse_zuerst: achse === 'Z' ? 'Y' : null, glb_abdruck: abdruck,
      }));
    }));
    await ladeMappe();
    registriereModellLaden(ladeWirt());
  });
  afterEach(() => vi.unstubAllGlobals());

  const frage = { satz: '', angabe: null, knoepfe: [] } as never;

  it('nennt das gezeigte Modell und legt es danach mit der neuen Achse an', async () => {
    expect(rechnetMitZOben()).toBe(false);
    rufe = [];
    await modellLadenWirt()!.achseWaehlen!(frage, 'Z');
    expect(bestellt).toMatchObject({ ort: 'ort-a', einstellungen: { up_axis: 'Z' }, modell: abdruck });
    expect(rufe.some((r) => r.startsWith('./modell.glb'))).toBe(true);
    expect(rechnetMitZOben()).toBe(true);
    expect(modellLadeStand().hochachse).toEqual(vonYnachZ);
  });

  it('danach fragt sie die Standpunkte neu', async () => {
    const wahl = { richtungen: ['s'] } as never;
    const gefragt = () => rufe.filter((r) => r.includes('richtungen=s')).length;
    registriereStandpunkteAbfrage(standpunkteAbfrageDerMappe());
    standpunkteFuer(wahl);
    await Promise.resolve();
    standpunkteFuer(wahl);
    expect(gefragt()).toBe(1);
    await modellLadenWirt()!.achseWaehlen!(frage, 'Z');
    standpunkteFuer(wahl);
    expect(gefragt()).toBe(2);
  });

  it('die Bestellung nennt, was die Vorschau zeigt; ohne Wirt nichts', async () => {
    const genannt = async () => {
      let formular: FormData | null = null;
      vi.stubGlobal('fetch', vi.fn(async (_e: RequestInfo | URL, i?: RequestInit) => {
        if (i?.body instanceof FormData) formular = i.body;
        return new Response('{}', { status: 400 });
      }));
      await postRenderJob({ prompt: 'Haus', faithful: 0.8, samples: 8, nurCycles: true }).catch(() => undefined);
      expect(formular).not.toBeNull();
      return formular!.get('hochachse');
    };
    expect(await genannt()).toBe('Y');
    setzeHochachse(vonYnachZ);
    expect(await genannt()).toBe('Z');
    setzeHochachse(undefined as never);
    expect(await genannt()).toBeNull();
  });

  it('«Y oben behalten» legt das Modell nicht neu, die Grundlage gilt weiter', async () => {
    await modellLadenWirt()!.achseWaehlen!(frage, 'Y');
    await ladeMappe();
    const stand = modellStand(useProject.getState().doc);
    await modellLadenWirt()!.achseWaehlen!(frage, 'Y');
    expect(modellStand(useProject.getState().doc)).toBe(stand);
    await modellLadenWirt()!.achseWaehlen!(frage, 'Z');
    expect(modellStand(useProject.getState().doc)).not.toBe(stand);
  });

  it('ist das Modell inzwischen ein anderes, sagt sie es und ändert nichts', async () => {
    absage = 'Das Modell dieser Mappe ist inzwischen ein anderes. Nichts ist geändert.';
    await expect(modellLadenWirt()!.achseWaehlen!(frage, 'Z')).rejects.toThrow(`${absage} Lade die Knotenansicht neu.`);
    expect(rechnetMitZOben()).toBe(false);
  });
});
