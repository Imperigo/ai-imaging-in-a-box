// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ModellKnotenKoerper } from '../../kosmo-orbit/src/modules/vis/ModellKnoten';
import {
  beantworteModellFrage,
  ladeModellDatei,
  modellLadeStand,
  registriereModellLaden,
  setzeModellLadeZustand,
} from '../../kosmo-orbit/src/modules/vis/modell-laden';
import { ladeMappe, ladeWirt } from '../src/mappe';

/**
 * A1339, Runde 2: Gleicher Dateiname, anderer Inhalt. Der Modell-Knoten zeigt die Frage mit denselben
 * drei Knöpfen wie die Web-Seite. Ersetzt wird nur mit der Kennung der gezeigten Frage; dieselbe Datei
 * noch einmal zu wählen ist keine Antwort. Den echten Server fährt `tests/test_a1339_gleicher_name.py`.
 */
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const RUECKFRAGE = { kennung: 'abc', datei: 'Modell.ifc', mappe: 'Modell', fassung: 2, neue_mappe: 'Modell-2' };
const NOCH = { bauteile: 30, herkunft: 'IFC', mappe: 'Modell', fassung: 1 };
const FRAGE = { kennung: 'abc', datei: 'Modell.ifc', mappe: 'Modell', fassung: 2, neueMappe: 'Modell-2' };

let root: Root | null = null;
let ort: HTMLDivElement;
let anfragen: string[];
let antworte: (weg: string, methode: string) => Response | Promise<Response>;

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
const laden = (mehr: object) => ({ kennung: 'l1', datei: 'Modell.ifc', satz: 'Satz.', schritt: null, seit_s: 0, ...mehr });

beforeEach(() => {
  anfragen = [];
  vi.stubGlobal('fetch', vi.fn(async (e: RequestInfo | URL, i?: RequestInit) => {
    anfragen.push(`${i?.method ?? 'GET'} ${String(e)}`);
    return antworte(String(e), i?.method ?? 'GET');
  }));
  registriereModellLaden(ladeWirt());
  setzeModellLadeZustand({ stand: 'geladen', ...NOCH });
  ort = document.body.appendChild(document.createElement('div'));
  root = createRoot(ort);
  act(() => root!.render(<ModellKnotenKoerper bauteileImDokument={0} />));
});
afterEach(() => {
  act(() => root!.unmount());
  ort.remove();
  registriereModellLaden(null);
  vi.unstubAllGlobals();
});

const q = (id: string) => document.body.querySelector<HTMLElement>(`[data-testid="${id}"]`);
const zeigeFrage = () => act(() => setzeModellLadeZustand({ stand: 'fehler', satz: 'Satz.', noch: NOCH, frage: FRAGE }));

describe('A1339 · die Rückfrage im Modell-Knoten', () => {
  it('laden, gefragt werden, dieselbe Datei noch einmal: nie eine Antwort', async () => {
    antworte = (_weg, m) => (m === 'POST'
      ? json({ laden: laden({ stand: 'laeuft' }) }, 202)
      : json({ laden: laden({ stand: 'fehler', frage: 'abc' }), rueckfrage: RUECKFRAGE }));
    for (let i = 0; i < 2; i += 1) {
      await act(async () => { await ladeModellDatei(new File(['x'], 'Modell.ifc')); });
      expect(modellLadeStand().zustand).toMatchObject({ stand: 'fehler', frage: FRAGE, noch: NOCH });
    }
    expect(anfragen.some((a) => a.includes('antwort='))).toBe(false);
    const dialog = q('modell-frage')!;
    expect(dialog.textContent).toContain('«Modell.ifc»');
    expect(dialog.textContent).toContain('Noch ist nichts geändert.');
    expect([...dialog.querySelectorAll('[data-testid^=modell-antwort]')].map((b) => b.textContent))
      .toEqual(['Neue Fassung 2 von «Modell»', 'Neue Mappe «Modell-2»', 'Nichts ändern']);
    expect(q('modell-satz')!.textContent).toBe('Nichts geändert. «Modell.ifc» gibt es hier schon, mit anderem Inhalt.');
  }, 20000);

  it('die Frage eines anderen Ladens erscheint nicht als die eigene', async () => {
    antworte = (_weg, m) => (m === 'POST'
      ? json({ laden: laden({ stand: 'laeuft' }) }, 202)
      : json({ laden: laden({ stand: 'fehler' }), rueckfrage: RUECKFRAGE }));
    await act(async () => { await ladeModellDatei(new File(['x'], 'kaputt.ifc')); });
    expect(q('modell-frage')).toBeNull();
    expect(q('modell-satz')!.textContent).toBe('Satz.');
  }, 20000);

  it('«Nichts ändern» schickt die Kennung und zeigt das bisherige Modell', async () => {
    antworte = () => json({ laden: null });
    zeigeFrage();
    await act(async () => { q('modell-antwort-nichts')!.click(); });
    expect(anfragen).toEqual(['POST ./modell-laden?kennung=abc&antwort=nichts']);
    expect(modellLadeStand().zustand).toEqual({ stand: 'geladen', ...NOCH });
  });

  it('«Nichts ändern», obwohl die Mappe beim Wählen noch nicht da war: ihr Modell steht da', async () => {
    const mappe = { name: 'Modell', mappe: 'Modell', glb: true, huellbox_m: null, hochachse: 'z', grund: '',
      huellbox_vermerk: '', herkunft: 'IFC', bauteile: 30, fassung: 1 };
    antworte = (weg, m) => (m === 'POST' ? json({ laden: null })
      : weg.startsWith('./modell.glb') ? new Response(new ArrayBuffer(8)) : json(mappe));
    await act(async () => { await ladeMappe(); });
    act(() => setzeModellLadeZustand({ stand: 'fehler', satz: 'Satz.', frage: FRAGE }));
    await act(async () => { q('modell-antwort-nichts')!.click(); });
    expect(modellLadeStand().zustand).toMatchObject({ stand: 'geladen', ...NOCH });
  });

  it('Escape ist keine Antwort: Die Frage bleibt im Knoten und lässt sich wieder öffnen', async () => {
    antworte = () => json({ laden: null });
    zeigeFrage();
    await act(async () => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); });
    expect(q('modell-frage')).toBeNull();
    expect(anfragen).toEqual([]);
    expect(modellLadeStand().zustand).toMatchObject({ stand: 'fehler', frage: FRAGE });
    await act(async () => { q('modell-frage-oeffnen')!.click(); });
    expect(q('modell-frage')).not.toBeNull();
  });

  it('nicht mehr offen: der Satz des Servers und wieder «Andere Datei …»', async () => {
    antworte = () => json({ fehler: 'Diese Frage ist nicht mehr offen. Lade die Datei noch einmal.' }, 409);
    zeigeFrage();
    await act(async () => { q('modell-antwort-neue_fassung')!.click(); });
    expect(q('modell-satz')!.textContent).toContain('nicht mehr offen');
    expect(q('modell-datei-laden')).not.toBeNull();
  });

  it('bricht die Verbindung beim Antworten ab, bleibt die Frage stehen', async () => {
    antworte = () => { throw new TypeError('Failed to fetch'); };
    zeigeFrage();
    await act(async () => { q('modell-antwort-neue_fassung')!.click(); });
    expect(q('modell-frage')).not.toBeNull();
  });

  it('zwei schnelle Klicks sind eine Antwort', async () => {
    let fertig: (r: Response) => void = () => {};
    antworte = () => new Promise<Response>((f) => { fertig = f; });
    zeigeFrage();
    await act(async () => {
      const erste = beantworteModellFrage('nichts');
      expect(await beantworteModellFrage('neue_fassung')).toBeNull();
      fertig(json({ laden: null }));
      await erste;
    });
    expect(anfragen).toHaveLength(1);
  });

  it('neue Mappe zu einer Datei vom Mac: am Mac wird nichts geholt', async () => {
    antworte = () => json({ laden: laden({ stand: 'geladen', mappe: 'Modell-2', nur_am_heim_pc: true }) }, 202);
    zeigeFrage();
    await act(async () => { q('modell-antwort-neue_mappe')!.click(); });
    expect(anfragen).toEqual(['POST ./modell-laden?kennung=abc&antwort=neue_mappe']);
  });
});
