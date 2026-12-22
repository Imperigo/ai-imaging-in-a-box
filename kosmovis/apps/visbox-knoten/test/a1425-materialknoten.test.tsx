// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import {
  artUndHerkunft,
  evaluiereGraph,
  History,
  istBenanntesMaterial,
  istGelaendeName,
  istGlasName,
  JE_MATERIAL_PARAM,
  KosmoDoc,
  liesJeMaterial,
  modellMaterialien,
  oberflaecheMaterialien,
  parameterZeile,
  schreibeJeMaterial,
  setzeModellGlb,
  wasGilt,
  type VisGraph,
} from '@kosmo/kernel';
import { RenderScene } from '@kosmo/contracts';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { useVisRuntime } from '../../kosmo-orbit/src/modules/vis/vis-runtime';
import { GRUNDLAGEN_JE_STAND_PARAM, grundlageAmKnoten, mitGrundlageJeStand } from '../../kosmo-orbit/src/modules/vis/grundlage';
import { grundlagenNachfuehren, grundlageStandFuerKnoten } from '../../kosmo-orbit/src/modules/vis/vis-jobs';
import { groessteNodeHoehe, NodeCanvas } from '../../kosmo-orbit/src/modules/vis/NodeCanvas';
import { registriereModellLaden, setzeModellLadeZustand, type ModellLadeZustand } from '../../kosmo-orbit/src/modules/vis/modell-laden';
import { OBERFLAECHE_ZUORDNUNG_H } from '../../kosmo-orbit/src/modules/vis/OberflaecheKnoten';

/**
 * A1425: die Materialien des Modells beim Namen, am Knoten «Oberfläche». Die Fälle liegen in
 * `fixtures/a1425-materialien.json`; `tests/test_a1425_materialknoten.py` hält dieselbe Liste gegen
 * den Bildrechner.
 */
const FAELLE = JSON.parse(readFileSync(resolve(__dirname, 'fixtures/a1425-materialien.json'), 'utf8'));

function glb(js: unknown): ArrayBuffer {
  const roh = new TextEncoder().encode(JSON.stringify(js));
  const buf = new ArrayBuffer(20 + roh.length);
  const dv = new DataView(buf);
  dv.setUint32(0, 0x46546c67, true);
  dv.setUint32(4, 2, true);
  dv.setUint32(8, buf.byteLength, true);
  dv.setUint32(12, roh.length, true);
  dv.setUint32(16, 0x4e4f534a, true);
  new Uint8Array(buf, 20).set(roh);
  return buf;
}

/** Lauter Proxys: `n` Materialien, das k-te an k+1 Bauteilen. */
function proxys(namen: readonly string[]): ArrayBuffer {
  return glb({
    materials: namen.map((name) => ({ name })),
    meshes: namen.map((_, material) => ({ primitives: [{ material }] })),
    nodes: namen.flatMap((_, mesh) => Array.from({ length: mesh + 1 }, (_x, k) => ({ name: `IfcBuildingElementProxy_${mesh}_${k}`, mesh }))),
  });
}

(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
class StubResizeObserver {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
(globalThis as unknown as { ResizeObserver: typeof StubResizeObserver }).ResizeObserver = StubResizeObserver;

const q = (id: string): HTMLElement | null => document.body.querySelector(`[data-testid="${id}"]`);
const alle = (id: string): HTMLElement[] => [...document.body.querySelectorAll<HTMLElement>(`[data-testid="${id}"]`)];
const klick = (el: Element | null | undefined) => act(() => (el as HTMLElement).click());
const zeile = (name: string) => alle('mm-zeile').find((z) => z.querySelector('label')?.textContent === name);
const haken = (name: string) => zeile(name)?.querySelector('input');
const gilt = (name: string) => zeile(name)?.querySelector('.vis-mm-gilt')?.textContent;
function tippe(el: HTMLElement | null, wert: string): void {
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(el, wert);
    el!.dispatchEvent(new Event('input', { bubbles: true }));
  });
}

let root: Root | null = null;
let gid = '';
let ob = '';
const graph = () => useProject.getState().doc.get<VisGraph>(gid)!;
const params = () => graph().nodes.find((n) => n.id === ob)!.params;
const wahl = () => Object.fromEntries(liesJeMaterial(params()));
const setze = (typ: string, p?: Record<string, string | number | boolean>): string => {
  useProject.getState().runCommand('vis.nodeSetzen', { graphId: gid, typ, x: 40, y: 40, ...(p ? { params: p } : {}) });
  return graph().nodes.at(-1)!.id;
};
const verbinde = (from: string, fromPort: string, to: string, toPort: string) =>
  useProject.getState().runCommand('vis.verbinden', { graphId: gid, from, fromPort, to, toPort });
function zeige(): void {
  const el = document.body.appendChild(document.createElement('div'));
  root = createRoot(el);
  act(() => root!.render(<NodeCanvas graphId={gid} />));
}
const GELADEN = (): ModellLadeZustand => ({ stand: 'geladen', bauteile: 1, herkunft: 'IFC', mappe: 'Probe' });
/** Ein neues Modell, wie `mappe.ts` es meldet. */
const lade = (bytes: ArrayBuffer | null) =>
  act(() => {
    setzeModellGlb(bytes);
    setzeModellLadeZustand(GELADEN());
  });

beforeEach(() => {
  useProject.setState({ doc: new KosmoDoc(), history: new History(), journal: [], revision: 0, activeStoreyId: null, selection: [] });
  useVisRuntime.setState({ aktiverGraphId: null, laeufe: {} });
  gid = (useProject.getState().runCommand('vis.graphErstellen', { name: 'Probe' }).patches[0] as { id: string }).id;
  ob = setze('material');
  registriereModellLaden({ formate: ['IFC'], annehmen: '.ifc', laden: async () => GELADEN() });
  setzeModellGlb(glb(FAELLE.gltf));
  setzeModellLadeZustand(GELADEN());
});
afterEach(() => {
  if (root) act(() => root!.unmount());
  root = null;
  registriereModellLaden(null);
  setzeModellGlb(null);
  document.body.innerHTML = '';
});

describe('dieselben Regeln wie am Bildrechner', () => {
  it('liest Namen, Bauteile und was eine Wahl je Art trifft', () => {
    expect(modellMaterialien(glb(FAELLE.gltf))).toEqual(FAELLE.liste);
  });
  it('Art und Herkunft je Fall', () => {
    for (const f of FAELLE.arten) expect(artUndHerkunft(f.name, f), JSON.stringify(f)).toEqual({ art: f.art, herkunft: f.herkunft });
  });
  it('Gelände, Scheibe, benannt je Name', () => {
    for (const [n, soll] of Object.entries(FAELLE.namen)) expect([istGelaendeName(n), istGlasName(n), istBenanntesMaterial(n)], n).toEqual(soll);
  });
  it('was keine glb ist, gibt keine Liste und keinen Absturz', () => {
    expect(modellMaterialien(new ArrayBuffer(0))).toBeNull();
    expect(modellMaterialien(new TextEncoder().encode('kein glb, nur Text, der lang genug ist').buffer as ArrayBuffer)).toBeNull();
    expect(modellMaterialien(glb({}))).toEqual([]);
    expect(modellMaterialien(glb({ nodes: [{ mesh: 7, children: [0] }] }))).toEqual([]);
  });
});

describe('was gilt', () => {
  const m = (name: string) => modellMaterialien(glb(FAELLE.gltf))!.find((x) => x.name === name);
  it('eigene Wahl vor Art vor Datei; Gelände nimmt keine', () => {
    const arten = new Set(['fassade', 'dach', 'uebrige']);
    expect(wasGilt(m('Holz'), { id: 'fichte' }, arten)).toEqual({ stand: 'eigen', id: 'fichte' });
    expect(wasGilt(m('Holz'), undefined, arten)).toEqual({ stand: 'art', arten: ['uebrige', 'dach', 'fassade'], rest: 2 });
    expect(wasGilt(m('Holz'), undefined, new Set(['boden']))).toEqual({ stand: 'datei', farbe: true });
    expect(wasGilt(m('Dämmung'), undefined, new Set())).toEqual({ stand: 'datei', farbe: false });
    expect(wasGilt(m('Wiese'), { id: 'fichte' }, arten)).toEqual({ stand: 'gelaende' });
    expect(wasGilt(undefined, { id: 'fichte' }, arten)).toEqual({ stand: 'fehlt' });
  });
});

describe('die Bestellung', () => {
  it('ein Knoten von früher bestellt, was er bestellt hat', () => {
    expect(oberflaecheMaterialien(graph(), ob)).toBeNull();
    const mt = setze('materialTextur', { bibliothek: 'klinker' });
    verbinde(mt, 'material', ob, 'dach');
    expect(Object.keys(oberflaecheMaterialien(graph(), ob)!)).toEqual(['dach']);
    expect(params()).not.toHaveProperty(JE_MATERIAL_PARAM);
  });
  it('die Wahl beim Namen kommt bis in den Render-Auftrag und besteht den Vertrag', () => {
    const mt = setze('materialTextur', { bibliothek: 'klinker', massstab: 1, drehung: 0 });
    verbinde(mt, 'material', ob, 'fassade');
    const je = new Map(Object.entries({ 'beton roh': { id: 'fichte', massstab: 2, drehung: 90 }, 'Beton B25': { id: 'fichte', massstab: 2, drehung: 90 } }));
    useProject.getState().runCommand('vis.nodeParametrieren', { graphId: gid, nodeId: ob, params: { [JE_MATERIAL_PARAM]: schreibeJeMaterial(je) } });
    const komb = setze('kombinierer');
    const render = setze('render');
    verbinde(ob, 'material', komb, 'material');
    verbinde(komb, 'prompt', render, 'prompt');
    const { doc } = useProject.getState();
    const auftrag = evaluiereGraph(doc, graph()).renderAuftraege.get(render) as unknown as { materialien: unknown };
    expect(auftrag.materialien).toMatchObject({ je_material: FAELLE.bestellung.je_material, fassade: { id: 'klinker' } });
    const roh = JSON.parse(readFileSync(resolve(__dirname, '../../../packages/kosmo-contracts/test/fixtures/kv-materialien.json'), 'utf8'));
    const r = RenderScene.safeParse({ out: '', ...roh.scene, render: { ...roh.scene.render, materialien: auftrag.materialien } });
    expect(r.success && r.data.render.materialien).toEqual(auftrag.materialien);
  });
  it('ein kaputter Parameter und ein unbekannter Stoff bestellen nichts', () => {
    for (const roh of ['{', '[]', 'null', '7', '{"Holz":null}', '{"Holz":{"id":3}}', '{" ":{"id":"fichte"}}', '{"Holz":{"id":"gibt-es-nicht"}}']) {
      useProject.getState().runCommand('vis.nodeParametrieren', { graphId: gid, nodeId: ob, params: { [JE_MATERIAL_PARAM]: roh } });
      expect(oberflaecheMaterialien(graph(), ob), roh).toBeNull();
    }
  });
  it('dieselbe Wahl ist derselbe Text, in welcher Reihenfolge auch immer', () => {
    const a = { id: 'fichte' };
    expect(schreibeJeMaterial(new Map([['b', a], ['a', a]]))).toBe(schreibeJeMaterial(new Map([['a', a], ['b', a]])));
    expect(schreibeJeMaterial(new Map())).toBe('');
  });
  it('die Karte des Assistenten nennt die Änderung als Zahl', () => {
    expect(parameterZeile(graph().nodes[0], { [JE_MATERIAL_PARAM]: '{"Holz":{"id":"fichte"}}' }, {})).toContain('Materialien beim Namen: keine → 1');
  });
});

describe('der Knoten und sein Fenster', () => {
  it('sagt am Knoten, wie viele es sind, und wächst um den Knopf', () => {
    zeige();
    expect(q('modell-materialien-knopf')?.textContent).toBe('12 Materialien …');
    expect(groessteNodeHoehe('material')).toBeGreaterThanOrEqual(60 + OBERFLAECHE_ZUORDNUNG_H);
    expect(OBERFLAECHE_ZUORDNUNG_H).toBe(58);
  });

  it('zeigt Namen und Bauteile, das häufigste zuerst, und sucht', () => {
    zeige();
    klick(q('modell-materialien-knopf'));
    expect(alle('mm-zeile').map((z) => z.querySelector('label')?.textContent)).toEqual(FAELLE.liste.map((z: { name: string }) => z.name));
    expect(zeile('Holz')?.textContent).toContain('7 Bauteile');
    expect(zeile('Klar')?.textContent).toContain('1 Bauteil');
    tippe(q('mm-suche'), 'beton');
    expect(alle('mm-zeile')).toHaveLength(3);
    expect(q('mm-zahl')?.textContent).toBe('3 von 12');
    tippe(q('mm-suche'), 'gibt es nicht');
    expect(q('mm-nichts')).not.toBeNull();
    expect((q('mm-alle') as HTMLInputElement).disabled).toBe(true);
  });

  it('alle mit «Beton» auf einmal, mit EINEM Schritt zurück', () => {
    zeige();
    klick(q('modell-materialien-knopf'));
    tippe(q('mm-suche'), 'beton');
    klick(q('mm-alle'));
    expect(q('mm-markiert')?.textContent).toBe('3 markiert');
    klick(q('mm-stoff'));
    klick(document.body.querySelector('[role="option"][data-value="klinker"]'));
    klick(q('mm-belegen'));
    expect(wahl()).toEqual({ 'Beton C30/37': { id: 'klinker' }, 'Beton B25': { id: 'klinker' }, 'beton roh': { id: 'klinker' } });
    expect(gilt('Beton B25')).toBe('Eigene Wahl: Klinker');
    expect(q('modell-materialien-knopf')?.textContent).toBe('3 von 12 belegt …');
    klick(q('mm-zurueck'));
    expect(wahl()).toEqual({});
    expect((q('mm-zurueck') as HTMLButtonElement).disabled, 'nimmt nichts zurück, was vor dem Fenster war').toBe(true);
    expect(graph().nodes).toHaveLength(1);
  });

  it('EIN Schritt zurück auch, wenn es zu beiden Ständen schon eine Grundlage gibt', () => {
    const mt = setze('materialTextur', { bibliothek: 'klinker' });
    const komb = setze('kombinierer');
    const render = setze('render');
    verbinde(mt, 'material', ob, 'fassade');
    verbinde(ob, 'material', komb, 'material');
    verbinde(komb, 'prompt', render, 'prompt');
    const rp = () => graph().nodes.find((n) => n.id === render)!.params;
    const stand = () => {
      const { doc } = useProject.getState();
      return grundlageStandFuerKnoten(doc, evaluiereGraph(doc, graph()).renderAuftraege.get(render)!, rp());
    };
    const param = (nodeId: string, p: Record<string, string>) =>
      useProject.getState().runCommand('vis.nodeParametrieren', { graphId: gid, nodeId, params: p });
    const g = (id: string) => ({ id, seed: 1, kameras: 3, ebenen: [] });
    const ohne = mitGrundlageJeStand({}, stand(), g('gl-0000000000000001'));
    param(ob, { [JE_MATERIAL_PARAM]: '{"Holz":{"id":"fichte"}}' });
    const beide = mitGrundlageJeStand({ [GRUNDLAGEN_JE_STAND_PARAM]: ohne }, stand(), g('gl-0000000000000002'));
    param(ob, { [JE_MATERIAL_PARAM]: '' });
    param(render, { [GRUNDLAGEN_JE_STAND_PARAM]: beide });
    grundlagenNachfuehren(gid);
    expect(grundlageAmKnoten(rp())?.id).toBe('gl-0000000000000001');
    zeige();
    klick(q('modell-materialien-knopf'));
    klick(haken('Holz'));
    klick(q('mm-stoff'));
    klick(document.body.querySelector('[role="option"][data-value="fichte"]'));
    klick(q('mm-belegen'));
    expect(grundlageAmKnoten(rp())?.id).toBe('gl-0000000000000002');
    klick(q('mm-zurueck'));
    expect(wahl()).toEqual({});
    expect(grundlageAmKnoten(rp())?.id).toBe('gl-0000000000000001');
  });

  it('was markiert, aber nicht in der Suche ist, wird gesagt', () => {
    zeige();
    klick(q('modell-materialien-knopf'));
    klick(haken('Holz'));
    tippe(q('mm-suche'), 'beton');
    expect(q('mm-markiert')?.textContent).toBe('1 markiert, 1 nicht in der Suche');
  });

  it('hebt eine Wahl auf und lässt die anderen stehen', () => {
    zeige();
    klick(q('modell-materialien-knopf'));
    for (const n of ['Holz', 'Klar']) klick(haken(n));
    klick(q('mm-belegen'));
    klick(haken('Holz'));
    klick(q('mm-aufheben'));
    expect(Object.keys(wahl())).toEqual(['Klar']);
  });

  it('sagt je Material, was gilt', () => {
    const mt = setze('materialTextur', { bibliothek: 'klinker' });
    verbinde(mt, 'material', ob, 'fassade');
    zeige();
    klick(q('modell-materialien-knopf'));
    expect(gilt('Holz')).toBe('Fassade: Klinker; 5 Bauteile aus der Datei');
    expect(gilt('Ziegel_ä')).toBe('Fassade: Klinker');
    expect(gilt('Klar')).toBe('Farbe aus der Datei');
    expect(gilt('Dämmung')).toBe('Aus der Datei, dort ohne Farbe');
    expect(gilt('Wiese')).toBe('Gelände: bleibt, wie es ist');
    expect((haken('Wiese') as HTMLInputElement).disabled).toBe(true);
  });

  it('ein gewähltes Material, das nach dem Neuladen fehlt, steht zuoberst und geht wieder weg', () => {
    zeige();
    klick(q('modell-materialien-knopf'));
    klick(haken('Holz'));
    klick(q('mm-belegen'));
    lade(proxys(['Beton', 'Putz']));
    expect(q('modell-materialien-knopf')?.textContent).toBe('0 von 2 belegt, 1 fehlt …');
    expect(alle('mm-zeile')[0]?.dataset['stand']).toBe('fehlt');
    expect(gilt('Holz')).toContain('Fehlt im Modell, belegt mit');
    expect(q('mm-zahl')?.textContent).toBe('2 Materialien, 1 fehlt');
    klick(haken('Holz'));
    expect((q('mm-belegen') as HTMLButtonElement).disabled, 'was fehlt, lässt sich nicht neu belegen').toBe(true);
    klick(q('mm-aufheben'));
    expect(wahl()).toEqual({});
  });

  it('82 Namen: alle da, einer davon sehr lang und ganz zu lesen', () => {
    const namen = Array.from({ length: 82 }, (_, k) => (k === 40 ? 'Aussenwand Holzständer hinterlüftet '.repeat(6).trim() : `Stoff ${String(k).padStart(2, '0')}`));
    setzeModellGlb(proxys(namen));
    zeige();
    klick(q('modell-materialien-knopf'));
    expect(alle('mm-zeile')).toHaveLength(82);
    expect(zeile(namen[40]!)).toBeDefined();
    expect(zeile('Stoff 81')?.textContent).toContain('82 Bauteile');
  });

  it('ohne Modell sagt das Fenster, was fehlt', () => {
    setzeModellGlb(null);
    zeige();
    expect(q('modell-materialien-knopf')?.textContent).toBe('Materialien wählen …');
    klick(q('modell-materialien-knopf'));
    expect(q('mm-leer')?.textContent).toContain('Noch kein Modell geladen');
  });

  it('ein Modell ohne Materialnamen sagt das', () => {
    setzeModellGlb(glb({ nodes: [{ mesh: 0 }], meshes: [{ primitives: [{}] }] }));
    zeige();
    klick(q('modell-materialien-knopf'));
    expect(q('mm-leer')?.textContent).toContain('keine Materialnamen');
  });

  it('das Fenster gehört nicht zum Knoten: Klick und Taste darin wählen und ziehen nichts', () => {
    zeige();
    klick(q('modell-materialien-knopf'));
    expect(q('modell-materialien')?.closest('[data-testid^="vis-node"]')).toBeNull();
    klick(q('mm-zahl'));
    act(() => q('mm-zahl')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })));
    expect(q('vis-node-material')?.getAttribute('aria-pressed')).toBe('false');
    expect(graph().nodes[0]).toMatchObject({ x: 40, y: 40 });
    expect(q('modell-materialien')).not.toBeNull();
  });

  it('«Rückgängig» nimmt nur Schritte dieses Fensters, auch nach Strg+Z', () => {
    setzeModellGlb(proxys(['Beton', 'Holz', 'Dach']));
    useProject.getState().runCommand('vis.nodeParametrieren', { graphId: gid, nodeId: ob, params: { [JE_MATERIAL_PARAM]: '{"Dach":{"id":"fichte"}}' } });
    zeige();
    klick(q('modell-materialien-knopf'));
    const knopf = () => q('mm-zurueck') as HTMLButtonElement;
    for (const name of ['Beton', 'Holz']) {
      klick(haken(name));
      klick(q('mm-belegen'));
    }
    act(() => void useProject.getState().undo()); // Strg+Z
    klick(knopf());
    expect(Object.keys(wahl())).toEqual(['Dach']);
    expect(knopf().disabled).toBe(true);
    klick(knopf());
    expect(Object.keys(wahl())).toEqual(['Dach']);
  });

  it('ein Name nur aus Leerzeichen steht da und ist nicht wählbar', () => {
    setzeModellGlb(proxys(['Beton', '  ']));
    zeige();
    klick(q('modell-materialien-knopf'));
    expect((haken('(nur Leerzeichen)') as HTMLInputElement).disabled).toBe(true);
    klick(q('mm-alle'));
    klick(q('mm-belegen'));
    expect(Object.keys(wahl())).toEqual(['Beton']);
  });

  it('liegt ein belegtes Material nur noch am Gelände, zählt es am Knoten nicht als belegt', () => {
    const wiese = FAELLE.liste.find((m: { name: string }) => m.name === 'Wiese');
    expect(wiese.gelaende).toBe(wiese.bauteile);
    setzeModellGlb(glb(FAELLE.gltf));
    useProject.getState().runCommand('vis.nodeParametrieren', { graphId: gid, nodeId: ob, params: { [JE_MATERIAL_PARAM]: '{"Wiese":{"id":"fichte"}}' } });
    zeige();
    expect(q('modell-materialien-knopf')?.textContent).toBe(`0 von ${FAELLE.liste.length} belegt, 1 nur am Gelände …`);
    klick(q('modell-materialien-knopf'));
    expect(gilt('Wiese')).toBe('Nur noch am Gelände, die Wahl Fichte gilt dort nicht');
  });

  it('Teile mit derselben Kennung (glb aus KosmoOrbit) sind ein Bauteil', () => {
    const teil = (entityId: string) => ({ name: 'Tür', mesh: 0, extras: { entityId, kind: 'opening' } });
    const l = modellMaterialien(glb({ nodes: [teil('t1:rahmen'), teil('t1:blatt'), teil('t2')], meshes: [{ primitives: [{ material: 0 }] }], materials: [{ name: 'Holz' }] }));
    expect(l).toEqual([{ name: 'Holz', bauteile: 2, gelaende: 0, jeArt: { fenster: 2 }, fest: 0, farbe: true }]);
  });
});
