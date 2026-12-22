// @vitest-environment jsdom
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { KMeldungen, melde } from '@kosmo/ui';
import { ladeWirt, NACHFRAGE_MS, verfolge, type LadeStand } from '../src/mappe';

/**
 * A1292 «Modell laden in Klartext», Satz 3: Scheitert das Laden, steht der ganze Satz zusätzlich als
 * Meldung unten, bis der Architekt sie schliesst oder neu lädt. Der Knoten kürzt ihn auf vier Zeilen.
 */
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const FEHLT = 'Zum Umwandeln dieser Datei fehlt das Programm Blender. Nächster Schritt: Blender installieren, danach Visbox neu starten.';
const FRIST = 'Die Umwandlung hat das Zeitlimit überschritten und wurde abgebrochen. Nächster Schritt: ein kleineres Modell ausgeben.';
const TAG_MS = 24 * 60 * 60 * 1000;

let wurzel: Root;
let nr = 0;
/** Der nächste Ausgang am Heim-PC: ein Satz (gescheitert) oder `null` (das Laden läuft weiter). */
let ausgang: string | null = FEHLT;

const stand = (satz: string | null): LadeStand =>
  ({ kennung: `k${nr}`, datei: 'haus.obj', satz: satz ?? 'Die Datei wird gelesen …', seit_s: 0, stand: satz ? 'fehler' : 'laeuft' }) as LadeStand;
const antworte = (rumpf: unknown, status = 200) => new Response(JSON.stringify(rumpf), { status });

const karten = () => Array.from(document.querySelectorAll('[data-testid="meldung-fehler"] .k-meldung-text')).map((e) => e.textContent);
const lade = () => act(() => ladeWirt().laden(new File(['v 0 0 0'], 'haus.obj'), () => {}));
const vergehe = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(async () => {
  vi.useFakeTimers();
  ausgang = FEHLT;
  vi.stubGlobal('fetch', vi.fn(async (_weg: string, art?: RequestInit) => {
    if (art?.method === 'POST') nr += 1;
    return antworte({ laden: stand(ausgang) });
  }));
  const ort = document.createElement('div');
  document.body.append(ort);
  wurzel = createRoot(ort);
  await act(() => wurzel.render(createElement(KMeldungen)));
});

afterEach(async () => {
  // Zuerst alles schliessen, was die Probe stehen liess: der Speicher der Meldungen gilt je Datei.
  for (let i = 0; i < 6; i += 1) {
    await act(() => document.querySelectorAll<HTMLButtonElement>('.k-meldung-schliessen').forEach((k) => k.click()));
    await vergehe(1000);
  }
  await act(() => wurzel.unmount());
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('A1292: der Fehlersatz als Meldung unten', () => {
  it('steht ganz da, auch nach einem Tag', async () => {
    const ende = await lade();
    expect(ende).toMatchObject({ stand: 'fehler', satz: FEHLT });
    expect(karten()).toEqual([FEHLT]);
    await vergehe(TAG_MS);
    expect(karten()).toEqual([FEHLT]);
  });

  it('geht mit dem Schliessen weg und kommt nicht wieder', async () => {
    await lade();
    await act(() => document.querySelector<HTMLButtonElement>('.k-meldung-schliessen')!.click());
    await vergehe(5000);
    expect(karten()).toEqual([]);
  });

  it('ein neuer Versuch räumt die alte Meldung schon beim Beginn weg', async () => {
    await lade();
    ausgang = null; // läuft noch
    let fertig: Promise<unknown> = Promise.resolve();
    await act(async () => {
      fertig = ladeWirt().laden(new File(['v'], 'haus.obj'), () => {});
      await vi.advanceTimersByTimeAsync(NACHFRAGE_MS);
    });
    expect(karten()).toEqual([]);
    ausgang = FRIST;
    await vergehe(NACHFRAGE_MS);
    await fertig;
    expect(karten()).toEqual([FRIST]);
  });

  it('zwei Fehlschläge hintereinander zeigen nur den neuen Satz', async () => {
    await lade();
    ausgang = FRIST;
    await lade();
    expect(karten()).toEqual([FRIST]);
  });

  it('zweimal derselbe Fehlschlag zeigt den Satz genau einmal, und er bleibt', async () => {
    await lade();
    await lade();
    await vergehe(TAG_MS);
    expect(karten()).toEqual([FEHLT]);
  });

  it.each([FRIST, FEHLT])('liegt die alte Meldung unter zwei anderen, taucht sie danach nicht wieder auf (%s)', async (neu) => {
    await lade();
    await act(() => {
      melde('Gesichert.', { dauerMs: 3000 });
      melde('Bild abgelegt.', { dauerMs: 3000 });
    });
    expect(karten()).toEqual([]);
    ausgang = neu;
    await lade();
    // Solange die alte noch verdeckt ist, darf das Aufräumen die neue nicht treffen.
    await vergehe(600);
    expect(karten()).toEqual([neu]);
    await vergehe(TAG_MS);
    expect(karten()).toEqual([neu]);
  });

  it('auch eine Absage des Heim-PC und ein Abbruch der Verbindung stehen unten', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => antworte({ fehler: 'Die Datei ist zu gross.' }, 400)));
    await lade();
    expect(karten()).toEqual(['Die Datei ist zu gross.']);
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('Der Heim-PC antwortet nicht.'))));
    await expect(lade()).rejects.toThrow('Der Heim-PC antwortet nicht.');
    expect(karten()).toEqual(['Der Heim-PC antwortet nicht.']);
  });

  it('nach dem Neuladen der Seite weiter verfolgt: derselbe Satz unten', async () => {
    await act(() => verfolge(stand(FRIST), () => {}));
    expect(karten()).toEqual([FRIST]);
  });
});
