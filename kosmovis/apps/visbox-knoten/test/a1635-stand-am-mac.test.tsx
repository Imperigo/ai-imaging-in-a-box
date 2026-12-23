// @vitest-environment jsdom
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { execute, History, KosmoDoc, type VisGraph } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { useKosmoStatus } from '../../kosmo-orbit/src/state/kosmo-status';
import { behandle, entscheide, leereKiZustand, verwirfVorschlaege } from '../../kosmo-orbit/src/modules/vis/ki-werkzeuge';
import { _setzeGespraechZurueck, zeigeKosmo } from '../../kosmo-orbit/src/shell/kosmo-gespraech';
import { haengeBrowserAssistentAn, statuszeileVon } from '../src/assistent-browser';
import { haengeKiAn } from '../src/ki-wirt';
import { VisboxAssistent } from '../src/kopf';
import { haengeWirtAn, type VisboxWirt } from '../src/wirt-bruecke';

/**
 * VISBOX-EIGEN (A1635): In der Mac-App steht unter jeder Antwort dieselbe Zeile wie im Browser.
 *
 * Die App führt die Zeile selbst nach (`Antwortstand.zeile` im Kern), denn ihr Gespräch überlebt ein
 * Neuladen der Seite. Damit beide wortgleich bleiben, hält `fixtures/a1635-stand.json` fest, was der
 * echte Werkzeugsatz meldet und was der Browser daraus macht; `LotStandTests` rechnet es im Kern der App
 * nach. Neu schreiben: `A1635_SCHREIBEN=1 npx vitest run test/a1635-stand-am-mac.test.tsx`.
 */

(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Tat = 'offen' | 'ja' | 'nein' | 'überholt' | 'verworfen';
/** Name, was neben den Karten feststeht, und was aus jeder Karte wird. */
const FAELLE: [string, string, Tat[]][] = [
  ['ohne Karte', '', []],
  ['angewendet ohne Karte', 'Angewendet: Kamera gesetzt', []],
  ['eine liegt', '', ['offen']],
  ['zwei liegen', '', ['offen', 'offen']],
  ['angewendet', '', ['ja']],
  ['abgelehnt', '', ['nein']],
  ['verworfen', '', ['verworfen']],
  ['ging nicht', '', ['überholt']],
  ['zwei angewendet', '', ['ja', 'ja']],
  ['zwei abgelehnt', '', ['nein', 'nein']],
  ['eine von zweien', '', ['ja', 'offen']],
  ['von allem', 'Angewendet: Kamera gesetzt', ['ja', 'nein', 'verworfen', 'überholt']],
  ['eine abgelehnt, zwei liegen', '', ['nein', 'offen', 'offen']],
  ['Lauf abgebrochen', 'Lauf abgebrochen', []],
  ['Lauf abgebrochen und angewendet', 'Lauf abgebrochen', ['ja']],
  ['unklar und abgelehnt', 'Stand unklar, bitte im Graphen nachsehen', ['nein']],
];
const DATEI = resolve(__dirname, 'fixtures/a1635-stand.json');

let ab: (() => void)[] = [];
let ereignisse: Record<string, any>[] = [];
const abhaengen = (): void => ab.splice(0).reverse().forEach((f) => f());

beforeEach(() => {
  leereKiZustand();
  _setzeGespraechZurueck();
  useKosmoStatus.setState({ zustand: 'idle', beschaeftigt: false, antwortBlase: null, auftrag: null });
});
afterEach(abhaengen);

/** Spielt einen Fall am echten Werkzeugsatz durch: was die App hört, und was im Browser steht. */
function spiele([name, fest, taten]: (typeof FAELLE)[number]) {
  const doc = new KosmoDoc();
  const graphId = (execute(doc, 'vis.graphErstellen', { name: 'G' }).patches[0] as { id: string }).id;
  taten.forEach((_, i) => execute(doc, 'vis.nodeSetzen', { graphId, typ: 'kamera', x: i * 100, y: 0 }));
  const knoten = doc.get<VisGraph>(graphId)!.nodes.map((n) => n.id);
  useProject.setState({ doc, history: new History(), journal: [] });
  leereKiZustand();
  ereignisse = [];
  ab = [
    haengeKiAn(window, { postMessage: (n: unknown) => void ereignisse.push(n as Record<string, any>) }),
    haengeBrowserAssistentAn(window, { holen: (() => Promise.resolve(new Response('{}'))) as unknown as typeof fetch, aufDemServer: true }),
  ];
  const karten = taten.map((_, i) => `A-${i + 1}`);
  karten.forEach((kennung, i) => {
    const r = behandle({ kennung, werkzeug: 'vis_nodeSchieben', argumente: { graphId, nodeId: knoten[i]!, x: i * 100, y: 50 }, urheber: 'assistent' }, 'karte');
    if (!('karte' in r)) throw new Error(r.sofort.text);
  });
  taten.forEach((tat, i) => {
    if (tat === 'überholt') useProject.getState().runCommand('vis.nodeLoeschen', { graphId, nodeId: knoten[i]! });
    if (tat === 'ja' || tat === 'überholt') entscheide(karten[i]!, true);
    if (tat === 'nein') entscheide(karten[i]!, false);
  });
  if (taten.includes('verworfen')) verwirfVorschlaege('Mappe gewechselt');
  const liegen = karten.length === 0 ? [] : [karten.length === 1 ? 'Vorschlag liegt bereit' : `${karten.length} Vorschläge liegen bereit`];
  const stand = { satz: [fest, ...liegen].filter(Boolean).join(' · ') || 'Nichts geändert', fest, karten };
  const zeile = statuszeileVon({ von: 'assistent', text: 'Erledigt.', stand } as never);
  abhaengen();
  // Kennungen des Graphs sind Zufall: Vom Ergebnis zählt nur der Anfang, von der Karte, was die App liest.
  const kurz = ereignisse.flatMap((e) => {
    if (e['art'] === 'karte') {
      const { kennung, werkzeug, art, urheber, zusammenfassung } = e['vorschlag'];
      return [{ art: 'karte', vorschlag: { kennung, werkzeug, art, urheber, zusammenfassung } }];
    }
    if (e['art'] !== 'entschieden') return [];
    const { kennung, ok, text } = e['ergebnis'];
    return [{ art: 'entschieden', kennung: e['kennung'], angewendet: e['angewendet'], ergebnis: { kennung, ok, text: `${String(text).split(':')[0]}: …` } }];
  });
  return { name, stand, ereignisse: kurz, zeile };
}

describe('A1635: die Zeile unter der Antwort in der Mac-App', () => {
  it('ist festgehalten, wie der Browser sie nachführt', () => {
    const ist = FAELLE.map(spiele);
    if (process.env['A1635_SCHREIBEN']) writeFileSync(DATEI, `${JSON.stringify(ist, null, 1)}\n`);
    expect(existsSync(DATEI) && JSON.parse(readFileSync(DATEI, 'utf-8'))).toEqual(ist);
  });

  // ---------------------------------------------------------------------------------- die Brücke
  const wirt = (): VisboxWirt => (window as unknown as { visboxWirt: VisboxWirt }).visboxWirt;
  const lage = (...beitraege: Record<string, unknown>[]) => ({
    assistent: { beitraege, wartet: false, hinweis: null, karte: null, stand: 'bereit', modell: 'm', feldSatz: null, grenzen: null, feld: null },
  });
  const zeilen = (): (string | null)[] => [...document.querySelectorAll('[data-testid="assistent-stand"]')].map((n) => n.textContent);

  function zeichne(): void {
    const halter = document.body.appendChild(document.createElement('div'));
    const root: Root = createRoot(halter);
    ab.push(haengeWirtAn(window, { postMessage: () => undefined }), () => {
      act(() => root.unmount());
      halter.remove();
    });
    act(() => root.render(<VisboxAssistent />));
    act(() => zeigeKosmo('gross'));
  }

  it('steht unter ihrer Antwort und folgt der App', () => {
    zeichne();
    const frage = { von: 'mensch', text: 'Kamera tiefer.' };
    act(() => wirt().lage(lage(frage, { von: 'assistent', text: 'Erledigt.', stand: 'Vorschlag liegt bereit' })));
    expect(zeilen()).toEqual(['Vorschlag liegt bereit']);
    expect(document.querySelector('[data-testid="assistent-stand"]')!.previousElementSibling!.textContent).toBe('Erledigt.');
    act(() => wirt().lage(lage(frage, { von: 'assistent', text: 'Erledigt.', stand: 'Nichts geändert · Vorschlag abgelehnt' })));
    expect(zeilen()).toEqual(['Nichts geändert · Vorschlag abgelehnt']);
  });

  it.each([[undefined], [null], [7], [''], ['Erledigt.'], ['Alles angewendet'], [{ satz: 'Nichts geändert' }]])(
    'steht nicht da, wenn die App nichts Bekanntes sagt: %j', (stand) => {
      zeichne();
      act(() => wirt().lage(lage({ von: 'assistent', text: 'Erledigt.', stand })));
      expect(document.querySelectorAll('[data-testid="assistent-beitrag"]')).toHaveLength(1);
      expect(zeilen()).toEqual([]);
    });

  it('steht nie unter der Frage', () => {
    zeichne();
    act(() => wirt().lage(lage({ von: 'mensch', text: 'Hallo', stand: 'Nichts geändert' })));
    expect(zeilen()).toEqual([]);
  });

  it('steht bei geschlossenem Feld auch in der Blase an der Kugel, genau einmal', () => {
    zeichne();
    act(() => zeigeKosmo('zu'));
    const antwort = lage({ von: 'assistent', text: 'Erledigt.', stand: 'Nichts geändert' });
    act(() => wirt().lage(antwort));
    act(() => wirt().lage(antwort));
    expect(useKosmoStatus.getState().antwortBlase!.text).toBe('Erledigt. · Nichts geändert');
  });

  it('kennt jeden Satz, den der Heim-PC bilden kann', () => {
    const kern = readFileSync(resolve(__dirname, '../../../../src/aiimaging/assistent.py'), 'utf-8');
    const saetze = [...kern.matchAll(/^STAND_(NICHTS|KARTE|ANGEWENDET|ABGEBROCHEN|UNKLAR) = "(.+)"$/gm)].map((m) => m[2]!);
    expect(saetze).toHaveLength(5);
    zeichne();
    for (const satz of [...saetze, '12 Vorschläge liegen bereit']) {
      act(() => wirt().lage(lage({ von: 'assistent', text: 'Erledigt.', stand: satz })));
      expect(zeilen()).toEqual([satz]);
    }
  });
});
