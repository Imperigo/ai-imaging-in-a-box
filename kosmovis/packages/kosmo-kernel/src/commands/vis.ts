import { z } from 'zod';
import { newId } from '../model/ids';
import type { VisEdge, VisGraph, VisNode } from '../model/entities';
import type { KosmoDoc, VisRenderWunsch } from '../model/doc';
import { evaluiereGraph, hatZyklus, KAMERA_RICHTUNGEN, richtungenAusWahl, stimmungAufruf, visPort, VIS_NODE_KATALOG, VIS_STIMMUNG_IDS, VIS_STIMMUNGEN } from '../derive/visgraph';
import {
  findeVariantenKnotenIn,
  gewaehlteAchsen,
  richtungenDerVariante,
  schreibeListe,
  VARIANTEN_QUELLE_PARAM,
  VARIANTEN_RICHTUNGEN_PARAM,
  VARIANTEN_TYP,
  variantenAchsenSatz,
  variantenAnzahl,
  variantenRenderKnoten,
  variantenStandLesen,
  variantenWarnt,
  variantenZaehlerSatz,
  verfuegbareEntwuerfe,
  verfuegbareStandpunkte,
  type VariantenAchsen,
} from '../derive/varianten';
import {
  UMFELD_TYP,
  umfeldAusParams,
  umfeldLadeSatz,
  umfeldParams,
  umfeldWort,
  VIS_UMFELD_DICHTEN,
  VIS_UMFELD_KATEGORIEN,
  UMFELD_ANZAHL_HOECHSTENS,
} from '../derive/umfeld';
import { CommandError, registerCommand } from './core';
import {
  knotenWort,
  neuerKnotenZeile,
  OHNE_FREIGABE_VARIANTEN,
  parameterZeile,
  rechnetOhneFreigabe,
  umgebungsHinweis,
  renderZeile,
  trennenZeile,
  verbindenZeile,
} from '../derive/vis-kartenzeile';

/**
 * Vis-Commands (V1-Finish P2) — der Render-Graph läuft über denselben
 * Command-Weg wie jedes Bauteil: Undo, Yjs, Journal, und Kosmo kann
 * Render-Graphen SPRECHEN (jedes Schema wird automatisch LLM-Tool).
 */

const ParamWert = z.union([z.string(), z.number(), z.boolean()]);

function requireGraph(doc: KosmoDoc, id: string): VisGraph {
  const e = doc.get<VisGraph>(id);
  if (!e || e.kind !== 'visgraph') throw new CommandError(`Render-Graph «${id}» existiert nicht`);
  merkeGraph(doc, e);
  return e;
}

/**
 * Kartenzeile mit Vorher → Nachher (Visbox-Owner-Entscheid 22.10.2026, `derive/vis-kartenzeile.ts`):
 * `execute()` ruft `summarize` erst NACH `doc.apply`, der Vorher-Wert steht dann nicht mehr im
 * Dokument. Darum merkt sich `requireGraph` den Graphen, den `run` gelesen hat, und `summarize`
 * nimmt ihn genau einmal (`vorherGraph`). Kein Zustand des Projekts, nur der Satz der Karte.
 */
const GELESEN = new WeakMap<KosmoDoc, Map<string, VisGraph>>();

function merkeGraph(doc: KosmoDoc, g: VisGraph): void {
  let m = GELESEN.get(doc);
  if (!m) GELESEN.set(doc, (m = new Map()));
  m.set(g.id, g);
}

/** Der Graph vor dem Lauf: der gemerkte, sonst der im Dokument (Probelauf ohne Änderung). */
function vorherGraph(doc: KosmoDoc | undefined, graphId: string): VisGraph | undefined {
  if (!doc) return undefined;
  const gemerkt = GELESEN.get(doc)?.get(graphId);
  GELESEN.get(doc)?.delete(graphId);
  const jetzt = doc.get<VisGraph>(graphId);
  return gemerkt ?? (jetzt?.kind === 'visgraph' ? jetzt : undefined);
}

function knotenIn(g: VisGraph | undefined, nodeId: string): VisNode | undefined {
  return g?.nodes.find((n) => n.id === nodeId);
}

function requireNode(graph: VisGraph, nodeId: string): VisNode {
  const n = graph.nodes.find((n) => n.id === nodeId);
  if (!n) throw new CommandError(`Node «${nodeId}» existiert nicht im Graphen`);
  return n;
}

export const createGraph = registerCommand({
  id: 'vis.graphErstellen',
  title: 'Render-Graph erstellen',
  description:
    'Erstellt einen leeren Render-Graphen (Node-Tree) in KosmoVis. Nodes kommen mit vis_nodeSetzen dazu, Verbindungen mit vis_verbinden.',
  params: z.object({ name: z.string().min(1).describe('z.B. «Wettbewerbsbilder»') }),
  summarize: (p) => `Neuer Render-Graph «${p.name}»`,
  run: (_doc, p) => {
    const graph: VisGraph = { id: newId('visgraph'), kind: 'visgraph', name: p.name, nodes: [], edges: [] };
    return [{ id: graph.id, before: null, after: graph }];
  },
});

export const addNode = registerCommand({
  id: 'vis.nodeSetzen',
  title: 'Node setzen',
  description: `Setzt einen Node in den Render-Graphen. Typen: ${Object.values(VIS_NODE_KATALOG)
    .map((t) => `${t.typ} (${t.hilfe})`)
    .join('; ')}`,
  params: z.object({
    graphId: z.string(),
    typ: z.string().describe('Node-Typ aus dem Katalog, z.B. «render»'),
    x: z.number().describe('Canvas-X'),
    y: z.number().describe('Canvas-Y'),
    params: z.record(z.string(), ParamWert).optional(),
  }),
  summarize: (p, doc) => {
    vorherGraph(doc, p.graphId);
    return neuerKnotenZeile(p.typ, p.params);
  },
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    const kat = VIS_NODE_KATALOG[p.typ];
    if (!kat) {
      throw new CommandError(`Unbekannter Node-Typ «${p.typ}» — Katalog: ${Object.keys(VIS_NODE_KATALOG).join(', ')}`);
    }
    // A0061: auch ein neuer Knoten kann keinen gesperrten Weg mitbringen.
    pruefeVomRenderParams(p.typ, p.params);
    const node: VisNode = {
      id: newId('node'),
      typ: p.typ,
      x: p.x,
      y: p.y,
      params: { ...kat.defaults, ...stimmungsParams(p.typ, p.params ?? {}) },
    };
    const after: VisGraph = { ...graph, nodes: [...graph.nodes, node] };
    return [{ id: graph.id, before: graph, after }];
  },
});

/**
 * Die acht Stimmungen als Satz fuer die Werkzeugbeschreibungen (Kennung und Anzeigename), aus
 * `VIS_STIMMUNGEN` — nie doppelt gepflegt. Anlass (Visbox, erster Claude-Lauf am Mac, 21.10.2026):
 * Claude kannte nur «morgen/abend/weiss», weil die Beschreibungen die Stimmungen nicht nannten.
 */
export const STIMMUNGEN_SATZ = VIS_STIMMUNG_IDS.map((id) => `${id} (${VIS_STIMMUNGEN[id]?.label ?? id})`).join(', ');

/**
 * Der Satz zum Stimmung-Knoten an `vis.nodeParametrieren` und `vis.nodeSetzen` — er sagt, was
 * `stimmungAufruf` tut (Visbox-Mac-Befund 0.3.33: Claude setzte nur `preset`, gerendert wurde die
 * alte Liste). Eine Probe haelt Satz und Verhalten zusammen (`kv-stimmung-preset.test.ts`).
 */
export const STIMMUNG_PARAM_SATZ =
  `Stimmung-Knoten: preset = EINE Stimmung, ersetzt die ganze Wahl; presets = mehrere als Text mit JSON-Liste, z.B. '["abend","nebel"]' (gewinnt vor preset, die erste in Katalog-Reihenfolge bestellt der Render-Knoten). Beide werden immer zusammen gesetzt. Stimmungen: ${STIMMUNGEN_SATZ}.`;

/** `params` eines Aufrufs am Stimmung-Knoten durch `stimmungAufruf` — Fehler als CommandError. */
function stimmungsParams(typ: string, params: Record<string, string | number | boolean>): Record<string, string | number | boolean> {
  if (typ !== 'stimmung') return params;
  const r = stimmungAufruf(params);
  if ('fehler' in r) throw new CommandError(r.fehler);
  return r.params;
}

export const setNodeParams = registerCommand({
  id: 'vis.nodeParametrieren',
  title: 'Node parametrieren',
  description:
    `Setzt Parameter eines Nodes (mischt in die bestehenden), z.B. den Text eines Prompt-Nodes, die Stimmung eines Stimmung-Nodes oder den Wert eines Zahl-Nodes. ${STIMMUNG_PARAM_SATZ}`,
  params: z.object({
    graphId: z.string(),
    nodeId: z.string(),
    params: z.record(z.string(), ParamWert),
  }),
  summarize: (p, doc) => {
    const vorher = knotenIn(vorherGraph(doc, p.graphId), p.nodeId);
    return parameterZeile(vorher, p.params, vorher?.params);
  },
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    const node = requireNode(graph, p.nodeId);
    // A0061: Vorschau und gesperrte Bildwerkzeuge sind am Render- und am Varianten-Knoten nicht waehlbar.
    pruefeVomRenderParams(node.typ, p.params);
    // Am Stimmung-Knoten setzt `preset` die Liste `presets` mit (und umgekehrt) — s. `stimmungAufruf`.
    const neu = stimmungsParams(node.typ, p.params);
    const after: VisGraph = {
      ...graph,
      // ?? {} statt n.params direkt: ein Node ohne params (Alt-Stand/Import)
      // darf hier nicht in einen halbkaputten Zustand gemischt werden.
      nodes: graph.nodes.map((n) => (n.id === node.id ? { ...n, params: { ...(n.params ?? {}), ...neu } } : n)),
    };
    return [{ id: graph.id, before: graph, after }];
  },
});

export const moveNode = registerCommand({
  id: 'vis.nodeSchieben',
  title: 'Node schieben',
  description: 'Verschiebt einen Node auf dem Canvas (ein Schritt pro Drag, nie pro Mausbewegung).',
  params: z.object({ graphId: z.string(), nodeId: z.string(), x: z.number(), y: z.number() }),
  summarize: (p, doc) => `Knoten «${knotenWort(knotenIn(vorherGraph(doc, p.graphId), p.nodeId)?.typ)}» verschieben`,
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    const node = requireNode(graph, p.nodeId);
    const after: VisGraph = {
      ...graph,
      nodes: graph.nodes.map((n) => (n.id === node.id ? { ...n, x: p.x, y: p.y } : n)),
    };
    return [{ id: graph.id, before: graph, after }];
  },
});

export const connect = registerCommand({
  id: 'vis.verbinden',
  title: 'Nodes verbinden',
  description:
    'Verbindet einen Ausgangs-Port mit einem Eingangs-Port (gleicher Typ: szene/bild/prompt/zahl/material). Ein belegter Eingang wird ersetzt (wie in Blender); Zyklen werden ehrlich abgelehnt.',
  params: z.object({
    graphId: z.string(),
    from: z.string().describe('Quell-Node'),
    fromPort: z.string().describe('Ausgangs-Port, z.B. «prompt»'),
    to: z.string().describe('Ziel-Node'),
    toPort: z.string().describe('Eingangs-Port, z.B. «stil»'),
  }),
  summarize: (p, doc) => {
    const g = vorherGraph(doc, p.graphId);
    return verbindenZeile(knotenIn(g, p.from), knotenIn(g, p.to), p.toPort);
  },
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    const von = requireNode(graph, p.from);
    const zu = requireNode(graph, p.to);
    if (von.id === zu.id) throw new CommandError('Ein Node kann nicht mit sich selbst verbunden werden');
    const aus = visPort(von.typ, p.fromPort, 'out');
    const ein = visPort(zu.typ, p.toPort, 'in');
    if (!aus) throw new CommandError(`Node ${von.typ} hat keinen Ausgang «${p.fromPort}»`);
    if (!ein) throw new CommandError(`Node ${zu.typ} hat keinen Eingang «${p.toPort}»`);
    if (aus.typ !== ein.typ) {
      throw new CommandError(`Port-Typen passen nicht: ${p.fromPort} ist ${aus.typ}, ${p.toPort} erwartet ${ein.typ}`);
    }
    // Entscheid 96 (Visbox, 15.10.2026): ein Eingang, der nur bestimmte Knotenarten nimmt
    // (`VisPort.nurVon`, heute «Skizze» am Render-Knoten).
    if (ein.nurVon && !ein.nurVon.includes(von.typ)) {
      throw new CommandError(
        `«${ein.label}» nimmt nur ${ein.nurVon.map((t) => `«${VIS_NODE_KATALOG[t]?.label ?? t}»`).join(', ')} — nicht «${VIS_NODE_KATALOG[von.typ]?.label ?? von.typ}»`,
      );
    }
    // Belegter Eingang wird ersetzt — erst dann auf Zyklus prüfen
    const ohneAlte = graph.edges.filter((e) => !(e.to === zu.id && e.toPort === p.toPort));
    if (hatZyklus(graph.nodes, ohneAlte, { from: von.id, to: zu.id })) {
      throw new CommandError('Diese Verbindung ergäbe einen Zyklus — Render-Graphen fliessen nur vorwärts');
    }
    const edge: VisEdge = { id: newId('edge'), from: von.id, fromPort: p.fromPort, to: zu.id, toPort: p.toPort };
    const after: VisGraph = { ...graph, edges: [...ohneAlte, edge] };
    return [{ id: graph.id, before: graph, after }];
  },
});

export const disconnect = registerCommand({
  id: 'vis.trennen',
  title: 'Verbindung trennen',
  description: 'Entfernt eine Verbindung aus dem Render-Graphen.',
  params: z.object({ graphId: z.string(), edgeId: z.string() }),
  summarize: (p, doc) => trennenZeile(vorherGraph(doc, p.graphId), p.edgeId),
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    if (!graph.edges.some((e) => e.id === p.edgeId)) {
      throw new CommandError(`Verbindung «${p.edgeId}» existiert nicht`);
    }
    const after: VisGraph = { ...graph, edges: graph.edges.filter((e) => e.id !== p.edgeId) };
    return [{ id: graph.id, before: graph, after }];
  },
});

export const removeNode = registerCommand({
  id: 'vis.nodeLoeschen',
  title: 'Node löschen',
  description: 'Löscht einen Node samt allen seinen Verbindungen.',
  params: z.object({ graphId: z.string(), nodeId: z.string() }),
  summarize: (p, doc) => `Knoten «${knotenWort(knotenIn(vorherGraph(doc, p.graphId), p.nodeId)?.typ)}» löschen, samt seinen Verbindungen`,
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    const node = requireNode(graph, p.nodeId);
    const after: VisGraph = {
      ...graph,
      nodes: graph.nodes.filter((n) => n.id !== node.id),
      edges: graph.edges.filter((e) => e.from !== node.id && e.to !== node.id),
    };
    return [{ id: graph.id, before: graph, after }];
  },
});

export const collapseNode = registerCommand({
  id: 'vis.nodeKollabieren',
  title: 'Node ein-/ausklappen',
  description:
    'Klappt einen Node im Render-Graphen ein (nur Kopf + Ports sichtbar, kein Körper) oder wieder aus.',
  params: z.object({ graphId: z.string(), nodeId: z.string(), collapsed: z.boolean() }),
  summarize: (p, doc) => `Knoten «${knotenWort(knotenIn(vorherGraph(doc, p.graphId), p.nodeId)?.typ)}» ${p.collapsed ? 'einklappen' : 'ausklappen'}`,
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    const node = requireNode(graph, p.nodeId);
    const after: VisGraph = {
      ...graph,
      nodes: graph.nodes.map((n) => (n.id === node.id ? { ...n, collapsed: p.collapsed } : n)),
    };
    return [{ id: graph.id, before: graph, after }];
  },
});

export const removeGraph = registerCommand({
  id: 'vis.graphLoeschen',
  title: 'Render-Graph löschen',
  description: 'Löscht einen ganzen Render-Graphen (undo-fähig).',
  params: z.object({ graphId: z.string() }),
  summarize: (p, doc) => {
    const g = vorherGraph(doc, p.graphId);
    return g ? `Render-Graph «${g.name}» löschen` : 'Render-Graph löschen';
  },
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    return [{ id: graph.id, before: graph, after: null }];
  },
});

/**
 * v0.8.4 PC2 (`docs/V084-SPEZ.md` E6/C-18) — echter Kernel-Command für
 * «Rendern». Der Command stellt NUR den AUFTRAG (welcher Node, welche
 * Kamera-Wahl, welche Stimmung, welcher Backbone, welche Auflösung) als
 * SettingsPatch — genau wie `design.schnittSetzen`/`publish.bueroSetzen`
 * läuft das über Yjs/Undo/`.kosmo`-Export wie jede andere Mutation. Die
 * tatsächliche AUSFÜHRUNG (Bridge-Fetch, Job-Status, Bild) ist bewusst NICHT
 * hier: sie ist Laufzeit (`apps/kosmo-orbit/src/modules/vis/vis-jobs.ts`
 * `sendeGraphRenderAuftrag()`, Status/Bild in `vis-runtime.ts` `laeufe`,
 * «Laufzeit ≠ Modell») — ein Kernel-Command darf keinen Netzwerk-Seiteneffekt
 * auslösen. `VisWorkspace.tsx` beobachtet dieses Feld (Executor) und stösst
 * `sendeGraphRenderAuftrag()` an, sobald ein frischer Auftrag erscheint.
 *
 * Weil dieser Command jetzt in der Registry steht, wird er über
 * `commandTools()` (`@kosmo/ai`) automatisch ein Kosmo-Werkzeug — Kosmo kann
 * Rendern vorschlagen/ausführen, genau wie jeden anderen Command.
 *
 * `kameraWahl` spiegelt `kosmo-contracts` `RenderScene.cameras`s
 * Literal-Modi `'auto'|'saved'` (neben dem expliziten Array, das der
 * Auto-Kamera-Node liefert) — `'saved'` bittet die HomeStation um ihre
 * eigenen gemerkten Kamera-Standpunkte, unabhängig vom App-seitigen
 * `GespeicherteAnsicht`-Konzept (Bild-Snapshots, kein Kamera-Zustand).
 * `backbone` spiegelt denselben Enum-Wortlaut wie `RenderScene.vis.backbone`.
 * Der Satz «kein Duplikat-Risiko» stand hier bis zum 19.08.2026 — und er war
 * falsch: die beiden Aufzaehlungen sind in genau diesem Punkt auseinander
 * gelaufen, bis der HomeStation-Befund 12 es sichtbar machte (`z-image-turbo`
 * fehlte in beiden, `'qwen'` war Vorgabe und konnte die Konditionierung
 * nicht). Additiv zu sein schuetzt vor Bruch, nicht vor Drift. DREI Orte
 * fuehren dieselbe Liste von Hand — hier, `model/doc.ts` (`VisRenderWunsch`)
 * und `contracts/render-scene.ts`. Sie werden jetzt gegeneinander gehalten:
 * `test/backbone-eine-liste.test.ts`.
 *
 * KEIN `Date.now()`/`Math.random()` in dieser Funktion (Determinismus/
 * Doppellauf-Test): der Auftrag trägt bewusst keinen Zeitstempel, s.
 * `VisRenderWunsch`-Kommentar in `model/doc.ts`.
 */
/**
 * A0061 (Owner-Entscheid «Immer vom Render», 31.10.2026, in der Steuerungs-Sitzung): jedes KI-Bild, das KosmoOrbit
 * bestellt, startet vom Beauty-Render derselben Kamera; Geometrie-Paesse allein (Tiefe, Kanten, Normalen) reichen
 * NICHT. Er schaerft den Masstreue-Entscheid vom 30.10. (A0049). Damit sind zwei Wege zu, die die Bildseite laut den
 * eigenen Belegen ohne Bildeingang des Beauty-Renders rechnet:
 *
 * - die Guete «Vorschau» (immer Z-Image Turbo, OHNE das Grundbild als Bildeingang, Visbox-Messung 346) — sie wird an
 *   jedem Eingang abgewiesen (`VORSCHAU_ABSAGE`); umgestellt wird sie nicht, denn das waere eine Aenderung der
 *   Bildseite, und KosmoVis bestellt dort nichts;
 * - jedes Bildwerkzeug, dessen Start vom Beauty-Render NICHT belegt ist (`BILDWERKZEUG_BEAUTY_EINGANG`). Unbekannt
 *   oder ungemessen heisst gesperrt, nicht geraten; freigegeben wird erst mit einer Messung (Heim-PC, A0051).
 *
 * Wo E153 (Qwen-Image 2.1 ohne Karte nur in der Vollautomatik mit echter Skizze) damit kollidiert, gilt der neuere
 * Entscheid: Qwen-Image 2.1 ist ungemessen und darum gesperrt. Die Sperre sitzt wie bei A0049 an der EINEN Engstelle
 * (`vis.render`, `vis.varianten`, dazu `vis.nodeParametrieren`/`vis.nodeSetzen` fuer die Wahl am Knoten); die App
 * sperrt als zweite Naht mit denselben Saetzen (`modules/vis/vom-render.ts`).
 */
export type VisBildwerkzeugId = 'z-image-turbo' | 'qwen' | 'flux2-klein' | 'flux-krea' | 'sdxl' | 'qwen-image-2.1';

/** Was ueber den Beauty-Bildeingang je Bildwerkzeug belegt ist — mit Beleg. Die Messgroesse von A0061. */
export const BILDWERKZEUG_BEAUTY_EINGANG: Readonly<
  Record<VisBildwerkzeugId, { readonly status: 'belegt' | 'gesperrt'; readonly grund: string; readonly beleg: string }>
> = {
  'z-image-turbo': {
    status: 'belegt',
    grund: 'startet ueber den eigenen Start vom Bild (die Pipeline selbst hat keinen Bildeingang)',
    beleg: 'Visbox auf-20261021-298 (eigener Start bringt das Ausgangsbild an; ohne ihn ging es verloren, auf-20260919-123)',
  },
  qwen: {
    status: 'gesperrt',
    grund: 'es nimmt als Bild nur die Tiefenkarte an, das Grundbild kommt nicht an',
    beleg: 'Visbox auf-20260818-09',
  },
  'qwen-image-2.1': {
    status: 'gesperrt',
    grund: 'ob es vom Grundbild ausgeht, ist noch nicht gemessen',
    beleg: 'keine Messung (ROADMAP 1632 misst nur: keine Tiefenfuehrung)',
  },
  sdxl: { status: 'gesperrt', grund: 'ob es vom Grundbild ausgeht, ist noch nicht gemessen', beleg: 'keine Messung' },
  'flux2-klein': { status: 'gesperrt', grund: 'ob es vom Grundbild ausgeht, ist noch nicht gemessen', beleg: 'keine Messung' },
  'flux-krea': { status: 'gesperrt', grund: 'ob es vom Grundbild ausgeht, ist noch nicht gemessen', beleg: 'keine Messung' },
};

/**
 * Der Absage-Satz fuer die Guete «Vorschau» — zugleich die Kurzhilfe am gesperrten Knopf.
 * VISBOX (A0093): Stand nach A0051b. In der Visbox startet die Vorschau an der Bruecke seit A0051b selbst vom
 * Grundbild; ob das Beauty-Render dabei ankommt, ist am Heim-PC nicht gemessen. Darum gesperrt bis zur Messung —
 * dieselbe Sperre wie in KosmoOrbit (A0061), nur ohne den dort richtigen, hier veralteten Grund «ohne Bildeingang».
 * A1631: der Satz steht auf dem Schirm, darum ohne Auftragsnummer, Datum und internen Entscheid; der Beleg steht hier.
 */
export const VORSCHAU_ABSAGE =
  'Keine Vorschau: gesperrt bis Messung. Ob das schnelle Bild wirklich vom Grundbild ausgeht und dein Gebäude richtig übernimmt, ist noch nicht gemessen. Bitte «Voll» wählen. Nichts wurde bestellt.';
/** Hängt an der Absage, wenn die alte Wahl an einem Varianten-Knoten steht: ohne Schalter, ein neuer rechnet «Voll». */
export const VORSCHAU_WEG_VARIANTEN =
  'Dieser Varianten-Knoten hat keinen Schalter dafür: Bitte einen neuen Varianten-Knoten setzen, er rechnet in «Voll».';

/** Ist dieses Bildwerkzeug bestellbar? Nur mit belegtem Beauty-Eingang; unbekannte Werte sind es nicht. */
export function bildwerkzeugVomRender(bw: string): boolean {
  return Object.prototype.hasOwnProperty.call(BILDWERKZEUG_BEAUTY_EINGANG, bw) && BILDWERKZEUG_BEAUTY_EINGANG[bw as VisBildwerkzeugId].status === 'belegt';
}

/** Der Absage-Satz fuer ein Bildwerkzeug ohne belegten Beauty-Eingang — sonst `null`. Leer = Vorgabe Z-Image Turbo. */
export function bildwerkzeugAbsage(bw: unknown): string | null {
  if (typeof bw !== 'string' || bw === '' || bildwerkzeugVomRender(bw)) return null;
  const e = Object.prototype.hasOwnProperty.call(BILDWERKZEUG_BEAUTY_EINGANG, bw) ? BILDWERKZEUG_BEAUTY_EINGANG[bw as VisBildwerkzeugId] : undefined;
  return (
    `Bildwerkzeug «${bw}» ist gesperrt: ${e ? e.grund : 'unbekannt, und dass es vom Grundbild ausgeht, ist nicht belegt'}. Jedes KI-Bild muss vom Grundbild derselben Kamera ausgehen, ` +
    'damit das Gebäude stimmt; frei wird das Werkzeug erst nach einer Messung am Heim-PC. Nichts wurde bestellt. Ohne Wahl rechnet Z-Image Turbo.'
  );
}

/** Die Absage fuer eine Wahl (`guete`, `backbone`) — an der Bestellung oder als Parameter am Knoten; sonst `null`. */
export function vomRenderAbsage(wahl: { guete?: unknown; backbone?: unknown } | null | undefined): string | null {
  if (!wahl) return null;
  if (wahl.guete === 'vorschau') return VORSCHAU_ABSAGE;
  return bildwerkzeugAbsage(wahl.backbone);
}

/** Knotentypen, an denen `guete`/`backbone` eine Bestellung festlegen. */
const VOM_RENDER_KNOTEN: ReadonlySet<string> = new Set(['render', VARIANTEN_TYP]);

/** Wirft die Absage, wenn die Parameter an einem Render- oder Varianten-Knoten einen gesperrten Weg waehlen. */
function pruefeVomRenderParams(typ: string, params: Record<string, unknown> | undefined): void {
  if (!VOM_RENDER_KNOTEN.has(typ)) return;
  const absage = vomRenderAbsage(params);
  if (absage) throw new CommandError(absage);
}

/**
 * A0256 (Owner-Entscheid Masstreue 30.10.2026, woertlich: «jedes bild muss basierend auf blender render und
 * multipasses laufen»): der Visbox-Entscheid 149 «Freies Bild» ist aufgehoben. Das Feld `freies_bild` steht in
 * keinem Eingabeschema mehr; hier, an der EINEN Engstelle (`vis.render`, `vis.varianten`), wird ein
 * `freies_bild: true` abgewiesen, BEVOR ein Patch entsteht (wie `FREIES_BILD_ABSAGE` in KosmoOrbit A0049 Runde 2).
 */
export const FREIES_BILD_ABSAGE =
  'Kein KI-Bild ohne Grundlage: «Freies Bild» gibt es nicht mehr, weil das Gebäude im Bild immer dem Modell entsprechen muss. Jedes KI-Bild rechnet auf einem Blender-Bild derselben Kamera samt dessen Ebenen, etwa der Tiefe. Nichts wurde bestellt.';

/** Die Sperre vor dem Schema: `z.preprocess` sieht die ROHEN Argumente (ein `z.object` wirft unbekannte Felder still weg). */
function ohneFreiesBild<T extends z.ZodType>(ziel: T) {
  return z.preprocess((roh, ctx) => {
    if (typeof roh === 'object' && roh !== null && (roh as { freies_bild?: unknown }).freies_bild === true) {
      ctx.addIssue({ code: 'custom', message: FREIES_BILD_ABSAGE, path: ['freies_bild'], input: roh });
    }
    return roh;
  }, ziel);
}

/** Wie `ohneFreiesBild`, fuer `vis.render`: Vorschau und gesperrte Bildwerkzeuge schon am Schema (Werkzeug-Pruefung). */
function nurVomRender<T extends z.ZodType>(ziel: T) {
  return z.preprocess((roh, ctx) => {
    if (typeof roh === 'object' && roh !== null) {
      const r = roh as { guete?: unknown; backbone?: unknown };
      if (r.guete === 'vorschau') ctx.addIssue({ code: 'custom', message: VORSCHAU_ABSAGE, path: ['guete'], input: roh });
      const bw = bildwerkzeugAbsage(r.backbone);
      if (bw) ctx.addIssue({ code: 'custom', message: bw, path: ['backbone'], input: roh });
    }
    return roh;
  }, ziel);
}

/** Mac-Probe 0.3.66: was `standpunkte` in Visbox nimmt (dort kennt der Kern keine eigenen). */
export const STANDPUNKTE_SATZ = 'ohne eigene Kameras die Richtungen des Heim-PCs, z. B. sSE oder «Südost» — nur diese werden gerechnet';

export const renderAuftrag = registerCommand({
  id: 'vis.render',
  title: 'Rendern',
  description:
    `Stellt einen Render-AUFTRAG für einen Render-Node: kameraWahl (auto = wie verbunden/Bridge-Default, saved = die von der HomeStation gemerkten Kamera-Standpunkte), optional Stimmungs-Preset (${STIMMUNGEN_SATZ}), KI-Backbone und Zielauflösung. Der Auftrag selbst ist Teil des Docs (undo-fähig) — die eigentliche Ausführung (Bridge-Job, Bild, Status) startet dieser Command NICHT selbst, das übernimmt die App-Laufzeit, sobald sie den Auftrag sieht.`,
  params: nurVomRender(ohneFreiesBild(z.object({
    graphId: z.string(),
    nodeId: z.string().describe('Render-Node im Graphen (Typ «render»)'),
    kameraWahl: z.enum(['auto', 'saved']).default('auto'),
    // Bauplan «Neue Knoten» K (Entscheid 110 B): die acht Stimmungen, wie `VIS_STIMMUNG_IDS`.
    stimmungPreset: z.enum(VIS_STIMMUNG_IDS).optional(),
    backbone: z.enum(['z-image-turbo', 'qwen', 'flux2-klein', 'flux-krea', 'sdxl', 'qwen-image-2.1']).optional(),
    // Nr. 85/84 (Vertrag 20.10.2026, Auflage 2): zwei flache Skalare, kein Tupel.
    grundlage: z.string().optional(),
    seed: z.number().int().min(0).max(2147483647).optional(),
    // Entscheid 104 (Blatt 29): Guete des KI-Schritts, ohne Beschreibung (Werkzeug-Budget; die
    // Luft-Probe misst +19 Token an der vollen Liste, die schlimmste Auswahl bleibt gleich).
    guete: z.enum(['vorschau', 'voll']).optional(),
    // A0256: das Feld `freies_bild` (Visbox-Entscheid 149) ist weg; `ohneFreiesBild` weist es ab.
    aufloesung: z
      .tuple([z.number().int().positive(), z.number().int().positive()])
      .optional()
      .describe('[Breite, Höhe] in Pixeln'),
  }))),
  summarize: (p, doc) => {
    vorherGraph(doc, p.graphId);
    return renderZeile(p);
  },
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    const node = requireNode(graph, p.nodeId);
    if (node.typ !== 'render') {
      throw new CommandError(`Node «${p.nodeId}» ist kein Render-Node (Typ «${node.typ}»)`);
    }
    // Nr. 85 Paket 2: eine Kennung, die keine Grundlage sein kann, wird hier abgewiesen statt erst
    // am Heim-PC — dieselbe Form wie im Vertrag (`RenderScene.vis.grundlage`).
    if (p.grundlage !== undefined && !/^gl-[0-9a-f]{16}$/.test(p.grundlage)) {
      throw new CommandError(`«${p.grundlage}» ist keine Grundlage — erwartet «gl-» und 16 Zeichen 0–9/a–f`);
    }
    // A0061: ohne Wahl im Aufruf gilt das Bildwerkzeug am Knoten — auch eine alte, gesperrte Wahl wird abgewiesen.
    if (p.backbone === undefined) {
      const absage = bildwerkzeugAbsage(node.params?.['backbone']);
      if (absage) throw new CommandError(absage);
    }
    const wunsch: VisRenderWunsch = {
      graphId: p.graphId,
      nodeId: p.nodeId,
      kameraWahl: p.kameraWahl,
      ...(p.stimmungPreset !== undefined ? { stimmungPreset: p.stimmungPreset } : {}),
      ...(p.backbone !== undefined ? { backbone: p.backbone } : {}),
      ...(p.aufloesung !== undefined ? { aufloesung: p.aufloesung } : {}),
      ...(p.grundlage !== undefined ? { grundlage: p.grundlage } : {}),
      ...(p.seed !== undefined ? { seed: p.seed } : {}),
      ...(p.guete !== undefined ? { guete: p.guete } : {}),
    };
    return [
      {
        settings: true as const,
        // Schmales Patch (nur `visRenderAuftrag`), Muster `design.schnittSetzen`:
        // `??  null` macht «vorher» explizit statt den Schlüssel wegzulassen —
        // ein Objekt-Spread löscht auf Undo sonst keine fehlenden Keys.
        before: { visRenderAuftrag: doc.settings.visRenderAuftrag ?? null },
        after: { visRenderAuftrag: wunsch },
      },
    ];
  },
});

/*
 * «Varianten mit einem Klick» (Owner-Entscheide 92/92a/92b der Visbox; L24 Bildweg Varianten,
 * E246) — ein Befehl `vis.varianten`, damit Kosmo und Claude den Bildweg von Demoauftrag 01
 * ohne eigenes Skript gehen koennen: bestellen und (mit `stand: true`) lesen. Rechnung in
 * `derive/varianten.ts`.
 *
 * Das Bestellen stellt — wie `vis.render` — nur den AUFTRAG ins Dokument: es setzt die
 * Achsen am Knoten und zaehlt `bestellNr` hoch. Senden ist Laufzeit (`modules/vis/varianten.ts`
 * der App): sie sieht den Befehl im Journal und schickt je Stimmung und Entwurf einen Auftrag an
 * die HomeStation. Kein Netz im Kern, kein Zeitstempel (Doppellauf-Probe). Freigegeben wird
 * NICHT hier: die Freigabe ist der Handgriff des Architekten («Alle freigeben» am Knoten).
 */

function findeVariantenKnoten(doc: KosmoDoc, graphId: string | undefined, nodeId: string | undefined): { graph: VisGraph; node: VisNode } {
  if (graphId !== undefined) requireGraph(doc, graphId);
  const treffer = findeVariantenKnotenIn(doc, graphId, nodeId);
  if (!treffer) {
    throw new CommandError(
      nodeId !== undefined
        ? `Node «${nodeId}» existiert nicht${graphId !== undefined ? ' im Graphen' : ''}`
        : 'Kein Varianten-Knoten — erst einen Knoten «varianten» hinter den Render-Knoten setzen (vis_nodeSetzen, vis_verbinden: Render.bild → Varianten.render).',
    );
  }
  if (treffer.node.typ !== VARIANTEN_TYP) {
    throw new CommandError(`Node «${treffer.node.id}» ist kein Varianten-Knoten (Typ «${treffer.node.typ}»)`);
  }
  return treffer;
}

interface VariantenAufloesung {
  graph: VisGraph;
  node: VisNode;
  achsen: VariantenAchsen;
  /** Der Kern kennt keine Standpunkte (Visbox): die Gegenseite rechnet ihre eigenen. */
  standpunkteDerGegenseite: boolean;
  /**
   * Mac-Probe 0.3.66: in diesem Fall die bestellten Richtungen der Gegenseite (Kuerzel) — nur diese rechnet sie.
   * Nicht am Knoten gespeichert (der Knoten zeigt dort keine Wahl): die App liest sie aus dem Befehl im Journal.
   */
  richtungen?: string[];
  /** S4b (373): die Richtungen der Auto-Kamera des Render-Knotens (bei eigenen Standpunkten im Modell). */
  auto?: true;
  /** S4b: der Aufruf nannte ausdruecklich Standpunkte des Modells. */
  modellGewuenscht?: true;
}

function loeseVariantenAuf(
  doc: KosmoDoc,
  p: { graphId?: string | undefined; nodeId?: string | undefined; standpunkte?: string[] | undefined; stimmungen?: string[] | undefined; entwuerfe?: string[] | undefined },
): VariantenAufloesung {
  const { graph, node } = findeVariantenKnoten(doc, p.graphId, p.nodeId);
  const render = variantenRenderKnoten(graph, node.id);
  if (!render) {
    throw new CommandError(
      'Der Varianten-Knoten hängt an keinem Render-Knoten — verbinde Render «Bild» mit Varianten «Render».',
    );
  }
  const standpunkte = verfuegbareStandpunkte(doc, graph, render.id).map((s) => s.name);
  const stimmungen = Object.keys(VIS_STIMMUNGEN);
  const entwuerfe = verfuegbareEntwuerfe(doc).map((e) => e.id);
  const unbekannt = (wahl: string[] | undefined, da: readonly string[], was: string) => {
    const fehlt = (wahl ?? []).filter((x) => !da.includes(x));
    if (fehlt.length > 0) {
      throw new CommandError(
        `${was} unbekannt: ${fehlt.map((x) => `«${x}»`).join(', ')} — verfügbar: ${da.length > 0 ? da.map((x) => `«${x}»`).join(', ') : 'keine'}`,
      );
    }
  };
  // Generalprobe 373 (S4b): rechnet der Render-Knoten mit der Auto-Kamera, sind ihre Richtungen waehlbar wie die
  // Standpunkte des Modells — eine Gruppe je Bestellung. Nennt der Aufruf Richtungen, gilt die Auto-Kamera; nennt er
  // Standpunkte des Modells, gelten diese.
  const autoAlle = evaluiereGraph(doc, graph).renderAuftraege.get(render.id)?.kamerasAuto?.richtungen;
  let quelleWunsch: 'auto' | 'modell' | undefined;
  if (standpunkte.length > 0 && autoAlle && autoAlle.length > 0 && p.standpunkte !== undefined && p.standpunkte.length > 0) {
    const alleModell = p.standpunkte.every((x) => standpunkte.includes(x));
    if (!alleModell) {
      const r = richtungenAusWahl(p.standpunkte);
      if (r.unbekannt.length > 0) {
        throw new CommandError(
          `Standpunkt unbekannt: ${r.unbekannt.map((x) => `«${x}»`).join(', ')} — verfügbar: ${[...standpunkte.map((x) => `«${x}»`), ...autoAlle.map((k) => `«${k}» (${KAMERA_RICHTUNGEN.find((x) => x.kuerzel === k)?.name ?? k})`)].join(', ')}; Richtungen und Standpunkte des Modells gehen nicht in eine Bestellung`,
        );
      }
      const fremd = r.richtungen.filter((k) => !autoAlle.includes(k));
      if (fremd.length > 0) {
        throw new CommandError(`Richtung nicht am Knoten «Kamera»: ${fremd.map((x) => `«${x}»`).join(', ')} — dort stehen ${autoAlle.map((x) => `«${x}»`).join(', ')}`);
      }
      quelleWunsch = 'auto';
    } else {
      quelleWunsch = 'modell';
    }
  }
  const autoWahl =
    quelleWunsch === 'auto'
      ? richtungenAusWahl(p.standpunkte ?? []).richtungen
      : quelleWunsch === 'modell'
        ? null
        : richtungenDerVariante(node.params, standpunkte.length, autoAlle);
  if (standpunkte.length > 0 && autoWahl === null) unbekannt(p.standpunkte, standpunkte, 'Standpunkt');
  // Mac-Probe 0.3.66 (Visbox): ohne eigene Standpunkte sind es die Richtungen der Gegenseite — bis hierhin fiel die
  // Wahl still weg, und der Heim-PC rechnete alle (GPU-Zeit, zaehlt gegen die Grenze je Stunde).
  let richtungen: string[] | undefined;
  if (standpunkte.length === 0 && p.standpunkte !== undefined && p.standpunkte.length > 0) {
    const r = richtungenAusWahl(p.standpunkte);
    if (r.unbekannt.length > 0) {
      throw new CommandError(
        `Standpunkt unbekannt: ${r.unbekannt.map((x) => `«${x}»`).join(', ')} — verfügbar: ${KAMERA_RICHTUNGEN.map((x) => `«${x.kuerzel}» (${x.name})`).join(', ')}`,
      );
    }
    richtungen = r.richtungen;
  }
  unbekannt(p.stimmungen, stimmungen, 'Stimmung');
  unbekannt(p.entwuerfe, entwuerfe, 'Entwurf');
  const params = {
    ...(node.params ?? {}),
    ...(p.standpunkte !== undefined && standpunkte.length > 0 && autoWahl === null ? { standpunkte: schreibeListe(p.standpunkte) } : {}),
    ...(p.stimmungen !== undefined ? { stimmungen: schreibeListe(p.stimmungen) } : {}),
    ...(p.entwuerfe !== undefined ? { entwuerfe: schreibeListe(p.entwuerfe) } : {}),
  };
  if (autoWahl !== null) {
    if (autoWahl.length === 0) throw new CommandError('Nichts zu bestellen — mindestens eine Richtung, eine Stimmung und ein Entwurf.');
    return {
      graph,
      node,
      achsen: { ...gewaehlteAchsen(params, standpunkte, stimmungen, entwuerfe), standpunkte: [] },
      standpunkteDerGegenseite: true,
      richtungen: autoWahl,
      auto: true,
    };
  }
  return {
    graph,
    node,
    achsen: gewaehlteAchsen(params, standpunkte, stimmungen, entwuerfe),
    standpunkteDerGegenseite: standpunkte.length === 0,
    ...(richtungen ? { richtungen } : {}),
    ...(quelleWunsch === 'modell' ? { modellGewuenscht: true } : {}),
  };
}

function bestellSatz(a: VariantenAufloesung): string {
  // Geräteprobe R60: fällt die Splat-Umgebung weg, sagt es auch die Antwort (s. `umgebungsHinweis`).
  const h = umgebungsHinweis();
  return h ? `${bestellSatzKern(a)} Ohne Umgebung: ${h}.` : bestellSatzKern(a);
}

function bestellSatzKern(a: VariantenAufloesung): string {
  const { standpunkte, stimmungen, entwuerfe } = a.achsen;
  const auftraege = stimmungen.length * entwuerfe.length;
  const auftragWort = `${auftraege} ${auftraege === 1 ? 'Auftrag' : 'Aufträge'}`;
  // Geräteprobe R57: in der Vollautomatik wartet keiner — der Satz sagt es (s. `rechnetOhneFreigabe`).
  const freigabe = rechnetOhneFreigabe() ? OHNE_FREIGABE_VARIANTEN : 'jeder wartet auf Freigabe';
  if (a.standpunkteDerGegenseite && a.richtungen) {
    const n = variantenAnzahl(a.richtungen.length, stimmungen.length, entwuerfe.length);
    const namen = a.richtungen.map((k) => KAMERA_RICHTUNGEN.find((r) => r.kuerzel === k)?.name ?? k).join(', ');
    return (
      `Varianten bestellt: ${variantenZaehlerSatz(a.richtungen.length, stimmungen.length, entwuerfe.length)} — ` +
      `nur ${namen}, ${auftragWort}${variantenWarnt(n) ? ', viele Bilder: das dauert' : ''}; ${freigabe} am Knoten «Varianten» (${a.node.id}).`
    );
  }
  if (a.standpunkteDerGegenseite) {
    return (
      `Varianten bestellt: ${auftragWort} (${stimmungen.length} × ${entwuerfe.length}), Standpunkte rechnet die ` +
      `HomeStation selbst — ${freigabe} am Knoten «Varianten» (${a.node.id}).`
    );
  }
  const n = variantenAnzahl(standpunkte.length, stimmungen.length, entwuerfe.length);
  return (
    `Varianten bestellt: ${variantenZaehlerSatz(standpunkte.length, stimmungen.length, entwuerfe.length)} — ` +
    `${variantenAchsenSatz(standpunkte.length, stimmungen.length, entwuerfe.length)}, ${auftragWort}` +
    `${variantenWarnt(n) ? ', viele Bilder: das dauert' : ''}; ${freigabe} am Knoten «Varianten» (${a.node.id}).`
  );
}

/**
 * EIN Befehl fuer Bestellen und Lesen (Integrator 15.10.2026: Sperre fuer neue Befehle und
 * laengere Beschreibungen, bis Buendel C eingespielt ist — in der vollen Werkzeugliste waren nur
 * noch 90 Token frei). Darum knapp: ohne `stand` bestellt er (Achsen am Knoten setzen,
 * `bestellNr` hochzaehlen, ein Rueckgaengig-Schritt, Karte wie `vis.render`); mit `stand: true`
 * aendert er nichts und gibt je Zelle Stand, Auftrag, Bild und Urteil zurueck — ohne Patch ist
 * das fuer Kosmo und Claude ein Lauf ohne Karte («ohne Änderung», `istLesenderLauf`).
 */
export const varianten = registerCommand({
  id: 'vis.varianten',
  title: 'Varianten',
  description:
    'Bestellt am Varianten-Knoten alle Kombinationen der Achsen; stand:true liest nur den Stand.',
  params: ohneFreiesBild(z.object({
    nodeId: z.string().optional(),
    // Mac-Probe 0.3.66: in Visbox (keine eigenen Standpunkte) die Richtungen des Heim-PCs — bis dahin still verworfen.
    standpunkte: z.array(z.string()).optional().describe(STANDPUNKTE_SATZ),
    stimmungen: z.array(z.string()).optional(),
    entwuerfe: z.array(z.string()).optional(),
    stand: z.boolean().optional(),
    // A0256: das Feld `freies_bild` (Visbox-Entscheid 149, Haken am Knoten) ist weg; `ohneFreiesBild` weist es ab.
  })),
  summarize: (p, doc) => {
    if (!doc) return 'Varianten';
    try {
      if (p.stand) {
        const { graph, node } = findeVariantenKnoten(doc, undefined, p.nodeId);
        return (
          variantenStandLesen(graph.id, node.id) ??
          `Varianten-Knoten «${node.id}»: der Stand der Bilder lebt in der laufenden App (KosmoVis), hier ist keine angemeldet.`
        );
      }
      return bestellSatz(loeseVariantenAuf(doc, p));
    } catch (err) {
      return `Varianten: ${err instanceof CommandError ? err.message : 'nicht auswertbar'}`;
    }
  },
  run: (doc, p) => {
    if (p.stand) {
      findeVariantenKnoten(doc, undefined, p.nodeId);
      return [];
    }
    const a = loeseVariantenAuf(doc, p);
    // A0061: eine alte Wahl am Knoten (Vorschau am Varianten-Knoten, ein gesperrtes Bildwerkzeug am Render-Knoten davor).
    // A1631: am Varianten-Knoten gibt es keinen Schalter «Güte»; der Satz nennt den Weg, den es dort gibt.
    if (a.node.params?.['guete'] === 'vorschau') throw new CommandError(`${VORSCHAU_ABSAGE} ${VORSCHAU_WEG_VARIANTEN}`);
    pruefeVomRenderParams('render', { backbone: variantenRenderKnoten(a.graph, a.node.id)?.params?.['backbone'] });
    const { standpunkte, stimmungen, entwuerfe } = a.achsen;
    if (stimmungen.length === 0 || entwuerfe.length === 0 || (!a.standpunkteDerGegenseite && standpunkte.length === 0)) {
      throw new CommandError('Nichts zu bestellen — mindestens ein Standpunkt, eine Stimmung und ein Entwurf.');
    }
    const alt = a.node.params ?? {};
    const bestellNr = (typeof alt['bestellNr'] === 'number' ? alt['bestellNr'] : 0) + 1;
    const params = {
      ...alt,
      ...(a.standpunkteDerGegenseite ? {} : { standpunkte: schreibeListe(standpunkte) }),
      // S4b (373): welche Gruppe diese Bestellung nahm — die Wahl bleibt am Knoten wie die der Standpunkte.
      ...(a.auto ? { [VARIANTEN_QUELLE_PARAM]: 'auto', [VARIANTEN_RICHTUNGEN_PARAM]: schreibeListe(a.richtungen ?? []) } : {}),
      ...(a.modellGewuenscht ? { [VARIANTEN_QUELLE_PARAM]: 'modell' } : {}),
      stimmungen: schreibeListe(stimmungen),
      entwuerfe: schreibeListe(entwuerfe),
      bestellNr,
    };
    const after: VisGraph = {
      ...a.graph,
      nodes: a.graph.nodes.map((n) => (n.id === a.node.id ? { ...n, params } : n)),
    };
    return [{ id: a.graph.id, before: a.graph, after }];
  },
});

/**
 * Knoten «Umfeld» in EINEM Schritt (Visbox-Owner-Wunsch 24.10.2026, Blatt 57): «Bäume und zwei Autos dazu»
 * soll nicht vier Werkzeugaufrufe brauchen (Knoten setzen, zwei Kanten, parametrieren). Steht schon ein
 * Umfeld-Knoten am Eingang «Szene» des Render-Knotens, werden nur seine Parameter gesetzt; sonst kommt einer
 * zwischen die Quelle der Szene (meist «Modell») und den Render-Knoten. Es lädt nichts und rechnet nichts —
 * das tut der Heim-PC beim nächsten Rendern (und nur mit seinem Schalter).
 */
export const umfeldSetzen = registerCommand({
  id: 'vis.umfeldSetzen',
  title: 'Umfeld setzen',
  description:
    `Setzt den Knoten «Umfeld» zwischen Modell und Render-Knoten (oder ändert den vorhandenen): Kategorien ${VIS_UMFELD_KATEGORIEN.map((k) => k.id).join(', ')}; Dichte ${VIS_UMFELD_DICHTEN.join('/')}; seed = Anordnung; anzahl = feste Zahl je baeume/buesche/autos (0..${UMFELD_ANZAHL_HOECHSTENS}), z.B. «zwei Autos» → anzahl {autos: 2}. Freie 3D-Modelle, nur CC0; geladen und gestellt am Heim-PC beim nächsten Rendern — nie im Haus, nie im Blick der Kameras auf das Haus.`,
  params: z.object({
    graphId: z.string(),
    renderId: z.string().optional().describe('Render-Knoten; ohne Angabe der einzige im Graphen'),
    kategorien: z.array(z.enum(['baeume', 'buesche', 'wiese', 'strasse', 'autos'])).min(1),
    dichte: z.enum(['wenig', 'mittel', 'viel']).optional(),
    seed: z.number().int().min(0).max(2147483647).optional(),
    anzahl: z
      .object({
        baeume: z.number().int().min(0).max(UMFELD_ANZAHL_HOECHSTENS).optional(),
        buesche: z.number().int().min(0).max(UMFELD_ANZAHL_HOECHSTENS).optional(),
        autos: z.number().int().min(0).max(UMFELD_ANZAHL_HOECHSTENS).optional(),
      })
      .optional(),
  }),
  summarize: (p, doc) => {
    vorherGraph(doc, p.graphId);
    const w = umfeldAusParams(umfeldParams(p));
    return `Umfeld: ${umfeldWort(w)}, Dichte ${p.dichte ?? 'mittel'}. ${umfeldLadeSatz(w)}`;
  },
  run: (doc, p) => {
    const graph = requireGraph(doc, p.graphId);
    const renders = graph.nodes.filter((n) => n.typ === 'render');
    const render = p.renderId ? requireNode(graph, p.renderId) : renders.length === 1 ? renders[0] : undefined;
    if (!render || render.typ !== 'render') {
      throw new CommandError(
        renders.length === 0 ? 'Kein Render-Knoten im Graphen — das Umfeld braucht einen.' : 'Mehrere Render-Knoten — bitte renderId angeben.',
      );
    }
    const kante = graph.edges.find((e) => e.to === render.id && e.toPort === 'szene');
    if (!kante) throw new CommandError('Am Render-Knoten hängt keine Szene — erst «Modell» an «Szene» verbinden.');
    const quelle = requireNode(graph, kante.from);
    const params = umfeldParams(p);
    if (quelle.typ === UMFELD_TYP) {
      const after: VisGraph = {
        ...graph,
        nodes: graph.nodes.map((n) => (n.id === quelle.id ? { ...n, params: { ...(n.params ?? {}), ...params } } : n)),
      };
      return [{ id: graph.id, before: graph, after }];
    }
    const node: VisNode = {
      id: newId('node'),
      typ: UMFELD_TYP,
      x: Math.round((quelle.x + render.x) / 2),
      y: Math.round(Math.max(quelle.y, render.y) + 160),
      params: { ...VIS_NODE_KATALOG[UMFELD_TYP]!.defaults, ...params },
    };
    const edges: VisEdge[] = [
      ...graph.edges.filter((e) => e.id !== kante.id),
      { id: newId('edge'), from: quelle.id, fromPort: kante.fromPort, to: node.id, toPort: 'szene' },
      { id: newId('edge'), from: node.id, fromPort: 'szene', to: render.id, toPort: 'szene' },
    ];
    const after: VisGraph = { ...graph, nodes: [...graph.nodes, node], edges };
    return [{ id: graph.id, before: graph, after }];
  },
});
