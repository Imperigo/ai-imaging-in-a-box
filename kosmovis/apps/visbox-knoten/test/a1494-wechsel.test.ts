// @vitest-environment jsdom
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { KMeldungen, melde as meldeUnten } from '@kosmo/ui';
import { graphDerNeuenMappe, oeffneGesichertenGraph, registriereGraphOeffnen } from '../src/graph-sichern';
import { ladeMappe, ladeWirt, registriereMappenWechsel, SATZ_NICHTS_EINTIPPEN, verfolge, type LadeStand } from '../src/mappe';

/**
 * A1494: Solange in eine andere Mappe geladen wird, steht da, dass man nichts eintippen soll; im Knoten
 * und unten, und danach nicht mehr. Den echten Server fährt `tests/test_a1494_ohne_rueckweg.py`.
 */
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
const mappe = (name: string) => ({ ort: `ort-${name}`, name, mappe: name, glb: true, huellbox_m: null, hochachse: 'z', grund: '', huellbox_vermerk: '', herkunft: 'IFC', bauteile: 1, fassung: 1 });
const laden = (mehr: object) => ({ kennung: 'l1', datei: 'haus.ifc', satz: 'Mappe «haus» angelegt.', schritt: null, seit_s: 0, mappe: 'haus', vorher: 'Umbau', stand: 'geladen', ...mehr }) as unknown as LadeStand;
const frage = { kennung: 'f1', datei: 'haus.ifc', mappe: 'Umbau', fassung: 2, neueMappe: 'haus' };

let root: Root;
let ort: HTMLElement;
let offen: string;
let staende: LadeStand[];
let saetze: string[];
const melde = (z: { satz?: string }) => void saetze.push(z.satz ?? '');
const unten = () => Array.from(document.querySelectorAll('.k-meldung-text')).map((e) => e.textContent ?? '');
const fahre = async <T>(weg: Promise<T>, waehrend: () => void = () => undefined) => {
  await act(async () => { await vi.advanceTimersByTimeAsync(100); });
  waehrend();
  await act(async () => { await vi.advanceTimersByTimeAsync(8000); });
  return weg;
};

beforeEach(async () => {
  vi.useFakeTimers();
  saetze = [];
  staende = [];
  offen = 'Umbau';
  vi.stubGlobal('fetch', vi.fn(async (e: RequestInfo | URL, i?: RequestInit) => {
    const weg = String(e);
    if (weg.startsWith('./modell.glb')) return new Response(new ArrayBuffer(8));
    if (weg.startsWith('./modell-laden')) {
      const jetzt = i?.method === 'POST' || staende.length < 2 ? staende[0]! : (staende.shift(), staende[0]!);
      if (jetzt.stand === 'geladen') offen = jetzt.mappe!;
      return json({ laden: jetzt });
    }
    return json(mappe(offen));
  }));
  ort = document.body.appendChild(document.createElement('div'));
  root = createRoot(ort);
  await act(async () => { root.render(createElement(KMeldungen)); });
  await ladeMappe();
});
afterEach(async () => {
  // Die Meldungen leben über die Probe hinaus: schliessen, und dem Aufräumer Zeit lassen.
  await act(async () => {
    document.querySelectorAll<HTMLButtonElement>('.k-meldung-schliessen').forEach((k) => k.click());
    await vi.advanceTimersByTimeAsync(3000);
  });
  expect(unten()).toEqual([]);
  await act(async () => { root.unmount(); });
  ort.remove();
  registriereMappenWechsel(null);
  registriereGraphOeffnen(null);
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('A1494 · Bitte jetzt nichts eintippen', () => {
  it.each(['neue_mappe', 'vorhandene'] as const)('steht nach «%s» im Knoten und unten, bis gewechselt ist', async (wahl) => {
    staende = [laden({ stand: 'laeuft', satz: 'wird umgewandelt' }), laden({})];
    const ende = await fahre(ladeWirt().antworten!(frage, wahl, melde), () => {
      expect(saetze.at(-1)).toBe(`${SATZ_NICHTS_EINTIPPEN} wird umgewandelt (0 s)`);
      expect(unten()).toEqual([`«haus.ifc» wird geladen. ${SATZ_NICHTS_EINTIPPEN}`]);
    });
    expect(ende).toMatchObject({ stand: 'geladen', mappe: 'haus', vorher: 'Umbau' });
    expect(unten()).toEqual(['Mappe «haus» angelegt.']);
  });

  it('ist das Laden sofort fertig, steht es, bis das Modell da ist', async () => {
    offen = 'haus';
    await fahre(verfolge(laden({}), melde));
    expect(saetze).toEqual([`${SATZ_NICHTS_EINTIPPEN} Das Modell wird geholt.`]);
    expect(unten()).toEqual(['Mappe «haus» angelegt.']);
  });

  it('bei einer neuen Fassung in der offenen Mappe steht es nicht', async () => {
    staende = [laden({ stand: 'laeuft', satz: 'wird umgewandelt' }), laden({ mappe: 'Umbau', vorher: null })];
    await fahre(ladeWirt().antworten!(frage, 'neue_fassung', melde), () => expect(unten()).toEqual([]));
    expect(saetze.every((s) => !s.includes(SATZ_NICHTS_EINTIPPEN))).toBe(true);
    expect(unten()).toEqual([]);
  });

  it('scheitert das Laden, steht der Grund da und nicht mehr die Bitte', async () => {
    staende = [laden({ stand: 'laeuft' }), laden({ stand: 'fehler', satz: 'Nicht lesbar.' })];
    await fahre(ladeWirt().antworten!(frage, 'neue_mappe', melde));
    expect(unten()).toEqual(['Nicht lesbar.']);
  });

  it('bleibt nach dem Neuladen der Seite doch die Mappe, geht die Bitte weg', async () => {
    staende = [laden({ stand: 'laeuft' }), laden({ mappe: 'Umbau', vorher: null })];
    await fahre(verfolge(staende[0]!, melde), () => expect(unten()).toHaveLength(1));
    expect(unten()).toEqual([]);
  });

  it('entsteht zur Datei vom Mac die neue Mappe nur am Heim-PC, steht es nicht', async () => {
    staende = [laden({ stand: 'laeuft', nur_am_heim_pc: true }), laden({ nur_am_heim_pc: true })];
    await fahre(ladeWirt().antworten!(frage, 'neue_mappe', melde), () => expect(unten()).toEqual([]));
    expect(saetze.every((s) => !s.includes(SATZ_NICHTS_EINTIPPEN))).toBe(true);
  });

  it('aus der Mappe am Mac steht es nicht, dort wechselt nichts', async () => {
    staende = [laden({ stand: 'laeuft', am_mac: true }), laden({ stand: 'fehler', am_mac: true, satz: 'Nicht lesbar.' })];
    await fahre(verfolge(staende[0]!, melde), () => expect(unten()).toEqual([]));
  });

  it('der Satz zum Lesefehler geht nach dem Lesen auch weg, wenn er gerade verdeckt lag', async () => {
    const lies = (status: number) => (async () => json({ graphen: [] }, status)) as unknown as typeof fetch;
    await act(async () => { await oeffneGesichertenGraph({ holen: lies(503), suche: '', sichern: () => undefined }); });
    expect(document.querySelector('[data-testid="graph-nochmals-laden"]')).not.toBeNull();
    await act(async () => { meldeUnten('eins'); meldeUnten('zwei'); });
    expect(unten()).toEqual(['eins', 'zwei']);
    await act(async () => { await graphDerNeuenMappe(lies(200)); });
    expect(unten()).toEqual(['eins', 'zwei']);
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(unten()).toEqual([]);
  });

  it('liess sich der bisherige Graph nie lesen, sagt es der Satz; nach gelungenem Lesen nicht mehr', async () => {
    const oeffne = (status: number) => oeffneGesichertenGraph({ holen: (async () => json({ graphen: [] }, status)) as unknown as typeof fetch, suche: '', sichern: () => undefined, zeigeSatz: () => undefined, schliesseSatz: () => undefined });
    await oeffne(503);
    offen = 'haus';
    expect((await fahre(verfolge(laden({}), melde)) as { satz: string }).satz).toContain('was du seither gemacht hast, ist nicht gesichert');
    await oeffne(200);
    expect((await fahre(verfolge(laden({}), melde)) as { satz: string }).satz).toBe('Mappe «haus» angelegt.');
  });
});
