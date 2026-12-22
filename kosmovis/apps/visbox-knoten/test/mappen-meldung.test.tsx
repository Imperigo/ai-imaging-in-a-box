// @vitest-environment jsdom
import { act } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/**
 * A0584 «Mappen-Meldung bleibt richtig»: die echte Wirtsseite (`main.tsx`) mit echter `ladeMappe` und echtem
 * Meldungswirt; nur die schweren Teile der Seite (Knotenfläche, Kopf, Insel, Brücken, Graph) sind Attrappen.
 */
vi.mock('../../kosmo-orbit/src/modules/vis/VisWorkspace', () => ({ VisWorkspace: () => null }));
vi.mock('../src/kopf', () => ({
  VisboxKopf: () => null,
  VisboxClaude: () => null,
  VisboxAssistent: () => null,
  meldeAssistentAn: () => {},
  meldePaletteAn: () => {},
  wechsleGespraech: () => {},
}));
vi.mock('../src/einstellungen', () => ({ VisboxEinstellungen: () => null }));
vi.mock('../src/graph-sichern', () => ({
  graphDerNeuenMappe: async () => {},
  ladeGesichertenGraph: async () => 0,
  registriereGraphOeffnen: () => {},
  sichereBeiAenderung: () => () => {},
}));
vi.mock('../src/ki-wirt', () => ({ haengeKiAn: () => {} }));
vi.mock('../src/wirt-bruecke', () => ({ haengeWirtAn: () => {}, meldeSichern: () => {} }));
vi.mock('../src/assistent-browser', () => ({ haengeBrowserAssistentAn: () => {} }));
vi.mock('../../kosmo-orbit/src/state/claude-anschluss', () => ({ haengeAnWerkzeugsatz: () => {} }));
vi.mock('../../kosmo-orbit/src/state/kosmo-coop', () => ({ haengeAnKiVerlauf: () => {} }));

(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const json = (status: number, rumpf: unknown) =>
  new Response(typeof rumpf === 'string' ? rumpf : JSON.stringify(rumpf), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
const MAPPE_OHNE_MODELL = { mappe: 'Probemappe', glb: false, grund: 'Die Mappe hat noch kein Modell.' };

/** Was der Heim-PC auf `./mappe` antwortet; je Probe gesetzt, mitten in der Probe umstellbar. */
let mappe: () => Promise<Response>;
let modell: () => Promise<Response>;

const karten = () => Array.from(document.querySelectorAll('.k-meldung-karte .k-meldung-text'), (e) => e.textContent);
const knopf = () => document.querySelector<HTMLButtonElement>('[data-testid="mappe-nochmals-laden"]');
const warte = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

async function oeffne() {
  await act(async () => void (await import('../src/main')));
  await warte(50);
}

beforeEach(() => {
  vi.resetModules();
  vi.useFakeTimers();
  document.body.innerHTML = '<div id="root"></div>';
  window.history.replaceState(null, '', '/knoten/');
  modell = async () => new Response('', { status: 404 });
  vi.stubGlobal(
    'fetch',
    vi.fn(async (ziel: unknown) => {
      const adresse = String(ziel);
      if (adresse.startsWith('./mappe')) return mappe();
      if (adresse.startsWith('./modell.glb')) return modell();
      return new Response('', { status: 404 });
    }),
  );
  vi.spyOn(console, 'error').mockImplementation(() => {});
});
afterEach(() => {
  act(() => {
    document.querySelectorAll<HTMLButtonElement>('.k-meldung-schliessen').forEach((k) => k.click());
  });
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const PROGRAMMTEXT = /Error|Failed|Unexpected|JSON|SyntaxError|TypeError|undefined/;
const OHNE_MAPPE = /^Noch keine Mappe mit Modell offen\. Im Knoten «Modell» auf «Datei laden …»/;

const FEHLERWEGE: [string, () => Promise<Response>, RegExp, boolean][] = [
  ['404 ohne Projekt', async () => json(404, { fehler: 'In /tmp/x liegt kein Projekt (projekt.json fehlt).' }), OHNE_MAPPE, false],
  [
    '404 mit Satz des Heim-PC',
    async () => json(404, { fehler: 'Eine Mappe «probe» gibt es auf diesem Heim-PC nicht.' }),
    /^Eine Mappe «probe» gibt es auf diesem Heim-PC nicht\. Die Visbox-Seite \(Palette am Logo\) zeigt, woran es liegt\.$/,
    true,
  ],
  [
    'Netzfehler',
    async () => Promise.reject(new TypeError('Failed to fetch')),
    /^Die Mappe lässt sich gerade nicht öffnen\. Die Visbox-Seite/,
    true,
  ],
  ['200 mit kaputtem JSON', async () => json(200, '{"mappe": "Probe'), /^Die Mappe lässt sich nicht lesen\. Klick «Nochmals laden»/, true],
];

describe('A0584 G1 und G2: die Meldung bleibt und spricht Deutsch', () => {
  for (const [name, antwort, satz, mitKnopf] of FEHLERWEGE) {
    it(`${name}: ein deutscher Satz mit nächstem Schritt, auch nach 10 s noch da`, async () => {
      mappe = antwort;
      await oeffne();
      await warte(10_000);
      expect(karten()).toHaveLength(1);
      expect(karten()[0]).toMatch(satz);
      expect(karten()[0]).not.toMatch(PROGRAMMTEXT);
      expect(knopf() !== null).toBe(mitKnopf);
    });
  }

  it('Modell der Mappe nicht ladbar: bleibt und nennt den nächsten Schritt', async () => {
    mappe = async () => json(200, { mappe: 'Probemappe', glb: true });
    await oeffne();
    await warte(10_000);
    expect(karten()).toEqual(['Das Modell der Mappe liess sich nicht laden. Klick «Nochmals laden».']);
  });

  it('der Fehler selbst geht ins Protokoll', async () => {
    mappe = async () => json(200, '{kaputt');
    await oeffne();
    expect(console.error).toHaveBeenCalledWith('Die Mappe liess sich nicht laden:', expect.any(Error));
  });

  it('der Architekt schliesst sie, und sie bleibt weg', async () => {
    mappe = async () => Promise.reject(new TypeError('Failed to fetch'));
    await oeffne();
    act(() => document.querySelector<HTMLButtonElement>('.k-meldung-schliessen')!.click());
    await warte(10_000);
    expect(karten()).toEqual([]);
  });

  it('«Nochmals laden» nach gelungenem Lesen: die Meldung geht, der neue Satz vergeht wie bisher', async () => {
    mappe = async () => json(200, '{kaputt');
    await oeffne();
    mappe = async () => json(200, MAPPE_OHNE_MODELL);
    act(() => knopf()!.click());
    await warte(50);
    expect(karten()).toEqual(['Die Mappe hat noch kein Modell.']);
    await warte(10_000);
    expect(karten()).toEqual([]);
  });

  it('«Nochmals laden» bei bleibendem Fehler: genau eine Karte', async () => {
    mappe = async () => json(200, '{kaputt');
    await oeffne();
    act(() => knopf()!.click());
    await warte(10_000);
    expect(karten()).toHaveLength(1);
    expect(knopf()).not.toBeNull();
  });

  it('die Mappe wird auf anderem Weg gelesen («Datei laden …»): die Meldung geht', async () => {
    mappe = async () => json(404, {});
    await oeffne();
    expect(karten()[0]).toMatch(OHNE_MAPPE);
    mappe = async () => json(200, MAPPE_OHNE_MODELL);
    const { ladeMappe } = await import('../src/mappe');
    await act(async () => void (await ladeMappe()));
    await warte(50);
    expect(karten()).toEqual([]);
  });

  it('bleibt: eine andere Änderung am Dokument schliesst die Meldung nicht', async () => {
    mappe = async () => json(404, {});
    await oeffne();
    const { useProject } = await import('../../kosmo-orbit/src/state/project-store');
    act(() => useProject.setState((s) => ({ revision: s.revision + 1 })));
    await warte(10_000);
    expect(karten()).toHaveLength(1);
  });

  it('ohne Projekt ist es ein Hinweis (wie A0468), eine kaputte Mappe ein Fehler', async () => {
    mappe = async () => json(404, {});
    await oeffne();
    expect(document.querySelector('[data-testid="meldung-info"]')).not.toBeNull();
    act(() => document.querySelector<HTMLButtonElement>('.k-meldung-schliessen')!.click());
    vi.resetModules();
    document.body.innerHTML = '<div id="root"></div>';
    mappe = async () => json(200, '{kaputt');
    await oeffne();
    expect(document.querySelector('[data-testid="meldung-fehler"]')).not.toBeNull();
  });

  it('bleibt: geschlossen wird nur die eigene Karte, nicht eine fremde', async () => {
    mappe = async () => json(404, {});
    await oeffne();
    const { melde } = await import('@kosmo/ui');
    act(() => melde('Fremder Satz', { dauerMs: 60_000 }));
    mappe = async () => json(200, MAPPE_OHNE_MODELL);
    const { ladeMappe } = await import('../src/mappe');
    await act(async () => void (await ladeMappe()));
    await warte(50);
    expect(karten()).toEqual(['Fremder Satz']);
  });
});
