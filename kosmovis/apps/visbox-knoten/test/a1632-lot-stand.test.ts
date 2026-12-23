// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { execute, History, KosmoDoc, type VisGraph } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { behandle, entscheide, leereKiZustand, verwirfVorschlaege } from '../../kosmo-orbit/src/modules/vis/ki-werkzeuge';
import { _setzeGespraechZurueck, sendeAnKosmo, useKosmoGespraech, zeigeKosmo } from '../../kosmo-orbit/src/shell/kosmo-gespraech';
import { haengeKiAn } from '../src/ki-wirt';
import { alsVerlauf, haengeBrowserAssistentAn, statuszeileVon, WEG_ASSISTENT } from '../src/assistent-browser';

/** VISBOX-EIGEN (A1632): Die Zeile unter einer alten Antwort stimmt nach jedem Entscheid über ihre Karten. */

let graphId = '';
let nodeId = '';
let ab: (() => void)[] = [];
let antwort: unknown = {};
let nummer = 0;

const holen = ((ziel: string) =>
  Promise.resolve(new Response(JSON.stringify(ziel === WEG_ASSISTENT ? antwort : {})))) as unknown as typeof fetch;
const zeile = (karten: string[], fest = '', satz = 'SATZ DES HEIM-PC') =>
  statuszeileVon({ von: 'assistent', text: 'Erledigt.', stand: { satz, fest, karten } } as never);
/** Legt eine Karte, die den Knoten verschiebt oder löscht → ihre Kennung. */
const lege = (werkzeug = 'vis_nodeSchieben'): string => {
  nummer += 1;
  const kennung = `A-9${nummer}`;
  const lage = werkzeug === 'vis_nodeSchieben' ? { x: nummer * 10, y: 0 } : {};
  const r = behandle({ kennung, werkzeug, argumente: { graphId, nodeId, ...lage }, urheber: 'assistent' }, 'karte');
  if (!('karte' in r)) throw new Error(r.sofort.text);
  return kennung;
};

beforeEach(() => {
  const doc = new KosmoDoc();
  graphId = (execute(doc, 'vis.graphErstellen', { name: 'G' }).patches[0] as { id: string }).id;
  execute(doc, 'vis.nodeSetzen', { graphId, typ: 'kamera', x: 0, y: 0 });
  nodeId = doc.get<VisGraph>(graphId)!.nodes[0]!.id;
  useProject.setState({ doc, history: new History(), journal: [] });
  leereKiZustand();
  _setzeGespraechZurueck();
  ab = [haengeKiAn(window, null), haengeBrowserAssistentAn(window, { holen, aufDemServer: true })];
});
afterEach(() => ab.reverse().forEach((f) => f()));

describe('A1632: die Zeile unter der Antwort', () => {
  it('ist der Satz des Heim-PC, solange nichts entschieden ist', () => {
    expect(zeile([])).toBe('SATZ DES HEIM-PC');
    expect(zeile([lege(), lege()])).toBe('SATZ DES HEIM-PC');
  });

  it('sagt nach «Anwenden», was angewendet ist, und nach «Ablehnen», dass nichts geändert ist', () => {
    const [ja, nein] = [lege(), lege()];
    entscheide(ja, true);
    entscheide(nein, false);
    expect(zeile([ja])).toMatch(/^Angewendet: .+/);
    expect(zeile([ja])).not.toContain(ja);
    expect(zeile([nein])).toBe('Nichts geändert · Vorschlag abgelehnt');
  });

  it('nennt bei mehreren Karten jede in ihrem Stand', () => {
    const [ja, nein, offen] = [lege(), lege(), lege()];
    entscheide(ja, true);
    entscheide(nein, false);
    expect(zeile([ja, nein, offen])).toMatch(/^Angewendet: .+ · Vorschlag liegt bereit · Vorschlag abgelehnt$/);
    expect(zeile([nein, offen, lege()])).toBe('2 Vorschläge liegen bereit · Vorschlag abgelehnt');
    expect(zeile([nein], 'Angewendet: Kamera')).toBe('Angewendet: Kamera · Vorschlag abgelehnt');
  });

  it('sagt nicht «Angewendet», wenn der Graph nicht mehr passte, und nichts Falsches nach dem Wechsel der Mappe', () => {
    const [zuerst, ueberholt, weg] = [lege('vis_nodeLoeschen'), lege(), lege()];
    entscheide(zuerst, true);
    entscheide(ueberholt, true);
    expect(zeile([ueberholt])).toBe('Nichts geändert · Vorschlag liess sich nicht anwenden');
    verwirfVorschlaege('Mappe gewechselt');
    expect(zeile([weg])).toBe('Nichts geändert · Vorschlag verworfen');
    expect(zeile([zuerst])).toMatch(/^Angewendet: /);
  });

  it('kommt vom Heim-PC mit der Antwort und geht nicht mit dem Verlauf hinaus', async () => {
    zeigeKosmo('gross');
    antwort = { antwort: 'Erledigt.', stand: { satz: 'Nichts geändert', fest: '', karten: [] } };
    sendeAnKosmo('Kamera tiefer.');
    await new Promise((r) => setTimeout(r, 20));
    const beitraege = useKosmoGespraech.getState().beitraege;
    expect(beitraege.map(statuszeileVon)).toEqual([null, 'Nichts geändert']);
    expect(alsVerlauf(beitraege)).toEqual([{ von: 'mensch', text: 'Kamera tiefer.' }, { von: 'assistent', text: 'Erledigt.' }]);
  });

  it.each([[undefined], [null], ['x'], [{}], [{ satz: 7 }], [{ satz: ' ' }]])('erfindet ohne Stand keinen: %j', async (stand) => {
    antwort = { antwort: 'Erledigt.', stand };
    sendeAnKosmo('Kamera tiefer.');
    await new Promise((r) => setTimeout(r, 20));
    expect(statuszeileVon(useKosmoGespraech.getState().beitraege.at(-1)!)).toBeNull();
  });
});
