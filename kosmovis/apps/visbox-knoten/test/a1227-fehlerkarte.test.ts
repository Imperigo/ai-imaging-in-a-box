// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { KMeldungen } from '@kosmo/ui';
import { History, KosmoDoc } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { oeffneGesichertenGraph, satzZurLesung, type GraphLesung } from '../src/graph-sichern';

/**
 * A1227 «Fehlerkarte lässt Knopf frei» (zerlegt aus A0832 nach Regel F7, G-A0832 R2 rot). Mit dem echten
 * Fehlersatz aus `lies_graph` (JSON-Fehler, rund 100 Zeichen) wurde die stehende Karte bei 1024 x 640
 * 171 px hoch und verdeckte «GRAPH-Insel öffnen» (4 von 6 Prüfpunkten frei, hell und dunkel, Stufe 3).
 *
 * jsdom hat kein Layout. Diese Probe hält deshalb zwei Dinge fest, die ohne Layout prüfbar sind:
 *  1. der volle Satz bleibt in der Karte lesbar (nichts wird gekürzt oder abgeschnitten im DOM);
 *  2. der Vertrag in `visbox.css`: die Karte beginnt rechts vom Knopf (gerechnet mit der GEMESSENEN Lage des
 *     Knopfs, Chromium, 19.12.2026) und ihr Text ist in der Höhe begrenzt und rollt, statt die Karte wachsen zu lassen.
 * Das Layout selbst misst `anhang/20261219-A1227/messe.js` in Chromium (6 Prüfpunkte, hell und dunkel).
 */

(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** Der echte Satz des Heim-PC aus `lies_graph` (knotenweg.py) bei kaputtem JSON, 100 Zeichen. */
const ECHTER_SATZ = "Der gesicherte Graph liess sich nicht lesen (Expecting ',' delimiter: line 1 column 345 (char 344)).";
/** Der längste Satz, der noch als «für Menschen» angehängt wird (240 Zeichen, `satzFuerMenschen`). */
const SATZ_240 = `${'Der gesicherte Graph liess sich nicht lesen und das Muster wiederholt sich im Text '.repeat(3)}`.slice(0, 239) + '.';
/** Ein Satz mit 300 Zeichen: er fällt aus `satzFuerMenschen` und kommt nie in die Karte, die Karte bleibt kurz. */
const SATZ_300 = `${'Der gesicherte Graph liess sich nicht lesen und das Muster wiederholt sich im Text '.repeat(4)}`.slice(0, 299) + '.';

/** Die gemessene Lage des Knopfs «GRAPH-Insel öffnen» (Chromium, 19.12.2026, Zustand fehler): Mitte 50 %, 137 px breit. */
const KNOPF_HALBBREIT = 68.5;
const FENSTER = [1024, 1440] as const;

const css = readFileSync(resolve(__dirname, '../src/visbox.css'), 'utf8');

/** Der Rumpf der ersten Regel, deren Selektor genau `selektor` ist (ohne Kommentare). */
function regel(selektor: string): string {
  const ohne = css.replace(/\/\*[\s\S]*?\*\//g, '');
  const norm = (s: string) => s.replace(/\s+/g, ' ').replace(/"/g, "'").trim();
  for (const m of ohne.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (norm(m[1]!) === norm(selektor)) return m[2]!;
  }
  return '';
}

const KARTE = ".app-wurzel .k-meldungen-host:has([data-testid='graph-nochmals-laden'])";
const TEXT = ".app-wurzel .k-meldung:has([data-testid='graph-nochmals-laden']) .k-meldung-text";

let wurzel: HTMLElement;
let root: Root;

beforeEach(() => {
  vi.useFakeTimers();
  useProject.setState({ doc: new KosmoDoc(), history: new History(), revision: 0 } as never);
  wurzel = document.createElement('div');
  document.body.appendChild(wurzel);
  root = createRoot(wurzel);
});
afterEach(() => {
  // Der Meldungsspeicher ist modulweit: jede stehende Karte über ihr ✕ schliessen, damit der nächste Fall leer beginnt.
  act(() => {
    for (const x of Array.from(document.querySelectorAll<HTMLButtonElement>('.k-meldung-schliessen'))) x.click();
  });
  act(() => root.unmount());
  wurzel.remove();
  vi.useRealTimers();
});

async function zeigeKarte(satz: string): Promise<HTMLElement | null> {
  await act(async () => root.render(createElement(KMeldungen)));
  const ok = (rumpf: string) => new Response(rumpf, { status: 200, headers: { 'Content-Type': 'application/json' } });
  let lesung: GraphLesung | null = null;
  await act(async () => {
    lesung = await oeffneGesichertenGraph({
      holen: vi.fn(async () => ok(JSON.stringify({ graphen: [], satz }))) as unknown as typeof fetch,
      suche: '?mappe=Probemappe',
    });
  });
  expect(lesung).not.toBeNull();
  return document.querySelector<HTMLElement>('[data-testid="graph-nochmals-laden"]')?.closest<HTMLElement>('.k-meldung') ?? null;
}

describe('A1227: der volle Satz bleibt in der Fehlerkarte lesbar', () => {
  for (const [name, satz] of [
    ['der echte Satz aus lies_graph (100 Zeichen)', ECHTER_SATZ],
    ['ein Satz mit 240 Zeichen (die Grenze für den Satz des Heim-PC)', SATZ_240],
    ['ein Satz mit 300 Zeichen (wird nicht angehängt, die Karte bleibt kurz)', SATZ_300],
  ] as const) {
    it(`${name}: Karte steht mit «Nochmals laden», der Satz steht ungekürzt im Text`, async () => {
      const karte = await zeigeKarte(satz);
      expect(karte, 'die Karte steht').not.toBeNull();
      const erwartet = satzZurLesung({ art: 'nicht_lesbar', satz });
      expect(karte!.querySelector('.k-meldung-text')!.textContent).toBe(erwartet);
      if (satz.length <= 240) expect(erwartet).toContain(satz);
    });
  }
});

describe('A1227: Vertrag in visbox.css, die Karte lässt «GRAPH-Insel öffnen» frei', () => {
  it('die Karte beginnt rechts vom Knopf, bei 1024 x 640 und bei 1440 x 900 (mindestens 8 px Luft)', () => {
    const rumpf = regel(KARTE);
    expect(rumpf, `Regel «${KARTE}» fehlt in visbox.css`).not.toBe('');
    const links = /left:\s*max\(([\s\S]*?)\);/.exec(rumpf)?.[1] ?? '';
    const abstand = /calc\(\s*50%\s*\+\s*(\d+(?:\.\d+)?)px\s*\)/.exec(links)?.[1];
    expect(abstand, 'left: max(<bisherige Kante>, calc(50% + N px))').toBeDefined();
    for (const breite of FENSTER) {
      const kanteKarte = breite * 0.5 + Number(abstand);
      const knopfRechts = breite * 0.5 + KNOPF_HALBBREIT;
      expect(kanteKarte - knopfRechts, `${breite} px Fenster: Luft zwischen Knopf und Karte`).toBeGreaterThanOrEqual(8);
    }
    // die bisherige Kante (Pille oder offene Leiste) gilt weiter, wenn sie weiter rechts liegt
    expect(links).toContain('--visbox-meldung-links');
  });

  it('der Text der Karte ist in der Höhe begrenzt und rollt, der Rest bleibt lesbar', () => {
    const rumpf = regel(TEXT);
    expect(rumpf, `Regel «${TEXT}» fehlt in visbox.css`).not.toBe('');
    expect(rumpf).toMatch(/overflow-y:\s*auto/);
    // der Text läuft über die ganze Kartenbreite, die Knöpfe stehen darunter (sonst bleiben dem Satz rund 170 px)
    expect(rumpf).toMatch(/flex:\s*1 1 100%/);
    expect(regel(".app-wurzel .k-meldung:has([data-testid='graph-nochmals-laden'])")).toMatch(/flex-wrap:\s*wrap/);
    expect(rumpf).toMatch(/max-height:\s*\d/);
    // höchstens 8 Zeilen (Zeilenhöhe der Karte gemessen: 19 px, Chromium 19.12.2026), sonst wächst sie über die Insel
    const hoehe = /max-height:\s*(\d+(?:\.\d+)?)lh/.exec(rumpf)?.[1] ?? /max-height:\s*(\d+(?:\.\d+)?)em/.exec(rumpf)?.[1];
    expect(Number(hoehe)).toBeGreaterThan(0);
    expect(Number(hoehe)).toBeLessThanOrEqual(8);
  });

  it('beide Regeln stehen nur für die Karte mit «Nochmals laden», keine andere Meldung ändert sich', () => {
    for (const regelname of [KARTE, TEXT]) expect(regelname).toContain('graph-nochmals-laden');
    const ohne = css.replace(/\/\*[\s\S]*?\*\//g, '');
    const betroffen = [...ohne.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter(
      (m) => /k-meldung/.test(m[1]!) && /max-height|overflow-y|flex-wrap|\bleft\s*:\s*max\(/.test(m[2]!),
    );
    expect(betroffen.length, 'die drei Regeln von A1227').toBe(3);
    for (const m of betroffen) expect(m[1], 'jede solche Regel gilt nur für die Fehlerkarte').toContain('graph-nochmals-laden');
  });
});
