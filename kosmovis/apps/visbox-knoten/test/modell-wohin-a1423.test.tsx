// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ModellKnotenKoerper } from '../../kosmo-orbit/src/modules/vis/ModellKnoten';
import {
  ladeModellDatei,
  modellLadeStand,
  registriereModellLaden,
  setzeModellLadeZustand,
} from '../../kosmo-orbit/src/modules/vis/modell-laden';
import { ladeMappe, ladeWirt } from '../src/mappe';
import { legeGraphen, renderGraphen, sichereBeiAenderung, sichereJetzt } from '../src/graph-sichern';
import type { VisGraph } from '@kosmo/kernel';

/**
 * A1423: Heisst die offene Mappe anders als die Datei, stellt der Knoten dieselbe Rückfrage mit anderen
 * Worten, vorgegeben die neue Mappe; danach führt ein Knopf zurück. Den echten Server und den
 * Bildschirm fährt `tests/test_a1423_wohin.py`.
 */
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const NOCH = { bauteile: 30, herkunft: 'IFC', mappe: 'Umbau', fassung: 1 };
const RUECKFRAGE = { kennung: 'abc', datei: 'haus.ifc', mappe: 'Umbau', fassung: 2, neue_mappe: 'haus-2',
  art: 'andere_mappe', vorhanden: { mappe: 'haus', fassung: 4 } };
const mappe = (name: string) => ({ ort: `ort-${name}`, name, mappe: name, glb: true, huellbox_m: null, hochachse: 'z', grund: '',
  huellbox_vermerk: '', herkunft: 'IFC', bauteile: 30, fassung: 1 });
const laden = (mehr: object) => ({ kennung: 'l1', datei: 'haus.ifc', satz: 'Satz.', schritt: null, seit_s: 0, ...mehr });
const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });

let root: Root | null = null;
let ort: HTMLDivElement;
let anfragen: string[];
let genannt: (FormDataEntryValue | null)[];
let antworte: (weg: string, methode: string) => Response;

beforeEach(() => {
  anfragen = [];
  vi.stubGlobal('fetch', vi.fn(async (e: RequestInfo | URL, i?: RequestInit) => {
    anfragen.push(`${i?.method ?? 'GET'} ${String(e)}`);
    if (i?.body instanceof FormData) genannt = [i.body.get('ort'), i.body.get('mappe')];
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
const oeffne = async (name: string) => {
  antworte = (weg) => (weg.startsWith('./modell.glb') ? new Response(new ArrayBuffer(8)) : json(mappe(name)));
  await act(async () => { await ladeMappe(); });
  anfragen.length = 0;
};
const waehle = () => act(async () => { await ladeModellDatei(new File(['x'], 'haus.ifc')); });

describe('A1423 · Laden sagt wohin', () => {
  it('nennt dem Heim-PC die offene Mappe und fragt, vorgegeben ist die neue', async () => {
    await oeffne('Umbau');
    antworte = (_w, m) => (m === 'POST' ? json({ laden: laden({ stand: 'laeuft' }) }, 202)
      : json({ laden: laden({ stand: 'fehler', frage_mappe: 'abc' }), rueckfrage: RUECKFRAGE }));
    await waehle();
    expect(genannt).toEqual(['ort-Umbau', 'Umbau']);
    const dialog = q('modell-frage')!;
    expect(dialog.textContent).toContain('offen ist die Mappe «Umbau»');
    expect(dialog.textContent).not.toContain('liegt schon eine Datei dieses Namens');
    const knoepfe = [...dialog.querySelectorAll<HTMLElement>('[data-testid^=modell-antwort]')];
    expect(knoepfe.map((b) => b.textContent)).toEqual(['Neue Mappe anlegen («haus-2»)',
      'In dieser Mappe ersetzen («Umbau»)', 'Neue Fassung 4 von «haus»', 'Nichts ändern']);
    expect(document.activeElement).toBe(knoepfe[0]);
    expect(q('modell-satz')!.textContent).toBe('Nichts geändert. In welche Mappe soll «haus.ifc»?');
    antworte = () => json({ laden: null });
    await act(async () => { q('modell-antwort-vorhandene')!.click(); });
    expect(anfragen.at(-1)).toBe('POST ./modell-laden?kennung=abc&antwort=vorhandene');
  }, 20000);

  it('nach der neuen Mappe steht der Knopf zurück; er öffnet die bisherige', async () => {
    await oeffne('Umbau');
    antworte = (weg, m) => (m === 'POST' ? json({ laden: laden({ stand: 'geladen', mappe: 'haus', vorher: 'Umbau', bauteile: 3 }) })
      : weg.startsWith('./modell.glb') ? new Response(new ArrayBuffer(8)) : json(mappe('haus')));
    await waehle();
    expect(q('modell-zurueck')!.textContent).toBe('Zurück zu «Umbau»');
    antworte = (weg, m) => (m === 'POST' ? json({ laden: laden({ stand: 'geladen' }) })
      : weg.startsWith('./modell.glb') ? new Response(new ArrayBuffer(8)) : json(mappe('Umbau')));
    anfragen.length = 0;
    await act(async () => { q('modell-zurueck')!.click(); });
    expect(anfragen[0]).toBe('POST ./modell-laden?zurueck=l1');
    expect(modellLadeStand().zustand).toMatchObject({ stand: 'geladen', ...NOCH });
    expect(q('modell-zurueck')).toBeNull();
  }, 20000);

  it('geht es nicht zurück, bleibt die neue Mappe, der Satz sagt warum, und der Knopf bleibt', async () => {
    setzeModellLadeZustand({ stand: 'geladen', ...NOCH, mappe: 'haus', satz: 'Satz.', zurueck: { kennung: 'l1', mappe: 'Umbau' } });
    antworte = () => json({ fehler: 'Die Mappe «Umbau» lässt sich nicht mehr öffnen.' }, 404);
    await act(async () => { await Promise.resolve(); });
    await act(async () => { q('modell-zurueck')!.click(); });
    expect(q('modell-satz')!.textContent).toContain('lässt sich nicht mehr öffnen');
    expect(modellLadeStand().zustand).toMatchObject({ stand: 'geladen', mappe: 'haus' });
    expect(q('modell-zurueck')).not.toBeNull();
  });

  it('bleibt das Modell in der offenen Mappe, steht kein Knopf zurück', async () => {
    await oeffne('Umbau');
    antworte = (weg, m) => (m === 'POST' ? json({ laden: laden({ stand: 'geladen', mappe: 'Umbau', vorher: null, fassung: 2 }) })
      : weg.startsWith('./modell.glb') ? new Response(new ArrayBuffer(8)) : json(mappe('Umbau')));
    await waehle();
    expect(modellLadeStand().zustand).toMatchObject({ stand: 'geladen', mappe: 'Umbau' });
    expect(q('modell-zurueck')).toBeNull();
  }, 20000);
});

describe('A1423 · vor dem Weg zurück ist alles gesichert', () => {
  const aendere = (id: string) =>
    legeGraphen([{ id, kind: 'visgraph', name: id, nodes: [{ id: 'n1', type: 'prompt', x: 0, y: 0, params: { text: 'Hof' } }], edges: [] } as unknown as VisGraph]);

  it('wartet auch auf eine Änderung, die während des Sicherns dazukam', async () => {
    const gesendet: string[] = [];
    const antworten: ((a: Response) => void)[] = [];
    const ab = sichereBeiAenderung((rumpf) => { gesendet.push(rumpf); return new Promise<Response>((r) => antworten.push(r)); }, 60000);
    let fertig = false;
    aendere('erste');
    const warten = sichereJetzt().then(() => { fertig = true; });
    aendere('zweite');
    void sichereJetzt();
    antworten[0]!(json({ stand: 's1' }));
    await vi.waitFor(() => expect(gesendet).toHaveLength(2));
    expect(fertig).toBe(false);
    expect(gesendet[1]).toBe(JSON.stringify({ graphen: renderGraphen() }));
    antworten[1]!(json({ stand: 's2' }));
    await warten;
    // Nichts Neues: Es wird nichts geschickt. Abgemeldet: Niemand sichert mehr.
    await sichereJetzt();
    ab();
    aendere('dritte');
    await sichereJetzt();
    expect(gesendet).toHaveLength(2);
  });

  it('weist der Heim-PC ab, sagt der Fehler warum', async () => {
    const ab = sichereBeiAenderung(async () => json({ fehler: 'Ein anderes Gerät hat gesichert.' }, 409), 60000);
    aendere('vierte');
    await expect(sichereJetzt()).rejects.toThrow('nicht gesichert, darum bleibt diese Mappe offen. Ein anderes Gerät hat gesichert.');
    ab();
  });
});
