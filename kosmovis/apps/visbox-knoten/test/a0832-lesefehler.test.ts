// @vitest-environment jsdom
import { createElement, act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { KMeldungen } from '@kosmo/ui';
import { History, KosmoDoc, type VisGraph } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { anfangFallsLeer } from '../../kosmo-orbit/src/modules/vis/start-graph';
import type { AutosaveLage } from '../../kosmo-orbit/src/state/project-vault';
import {
  graphDerNeuenMappe,
  ladeGesichertenGraph,
  satzZurLesung,
  oeffneGesichertenGraph,
  registriereGraphOeffnen,
  legeGraphen,
  renderGraphen,
  sichereBeiAenderung,
  sicherWeg,
  type GraphLesung,
} from '../src/graph-sichern';

/**
 * A0832 «Lesefehler legt nichts an» (externes Audit 24.11.2026, Befund V2, Wirt). Die Audit-Probe
 * «Lesefehler: der erste Aufbau schickt einen neuen Graph …» war grün, solange der Fehler da war: nach
 * einem 503 legte der Wirt den fertigen Anfang an und sicherte ihn über den gesicherten Graph. Hier der
 * richtige Vertrag: nur eine bestätigt leere Mappe bekommt den Anfang, gesichert wird erst nach einem
 * gelungenen Lesen, und ein Lesefehler zeigt einen Satz mit «Nochmals laden».
 */
const GRAPH: VisGraph = {
  id: 'visgraph_gesichert',
  kind: 'visgraph',
  name: 'Gesichert',
  nodes: [{ id: 'm', typ: 'modell', x: 40, y: 40, params: {} }],
  edges: [],
} as VisGraph;

const ok = (rumpf: string) => new Response(rumpf, { status: 200, headers: { 'Content-Type': 'application/json' } });

/** Wie `main.tsx`: Öffnen, Sichern mit 1 s Verzögerung, der Satz mit «Nochmals laden» wird mitgeschrieben. */
async function oeffne(holen: () => Promise<Response>) {
  const wege: string[] = [];
  const senden = vi.fn(async (_rumpf: string) => {
    wege.push(sicherWeg());
    return ok(JSON.stringify({ gesichert: true, stand: 'neu' }));
  });
  const saetze: { satz: string; nochmals: () => Promise<GraphLesung> }[] = [];
  let ab: (() => void) | null = null;
  const lesung = await oeffneGesichertenGraph({
    holen: vi.fn(holen) as unknown as typeof fetch,
    suche: '?mappe=Probemappe',
    sichern: () => {
      ab = sichereBeiAenderung(senden, 1000);
    },
    zeigeSatz: (satz, nochmals) => saetze.push({ satz, nochmals }),
  });
  // Die Knotenansicht ruft das bei jeder Revision (VisWorkspace), hier einmal von Hand.
  anfangFallsLeer();
  return { lesung, senden, wege, saetze, stopp: () => ab?.() };
}

beforeEach(() => {
  vi.useFakeTimers();
  useProject.setState({ doc: new KosmoDoc(), history: new History(), revision: 0 } as never);
});
afterEach(() => {
  vi.useRealTimers();
});

describe('A0832: ein Lesefehler beim Öffnen legt keinen Startgraph an und sichert nichts', () => {
  const FEHLER: [string, () => Promise<Response>][] = [
    ['HTTP 503', async () => new Response('', { status: 503 })],
    ['abgebrochenes JSON', async () => ok('{"graphen": [{"id": "visgraph_gesi')],
    [
      'leere Liste mit «satz» (Datei nicht lesbar)',
      async () => ok(JSON.stringify({ graphen: [], mappe: 'Probemappe', satz: 'Der gesicherte Graph lässt sich nicht lesen.' })),
    ],
    ['keine Antwort', async () => Promise.reject(new TypeError('Failed to fetch'))],
  ];

  for (const [name, holen] of FEHLER) {
    it(`nach ${name}: in 2 s kein Sicher-Aufruf, kein Startgraph, ein Satz mit «Nochmals laden»`, async () => {
      const { lesung, senden, saetze, stopp } = await oeffne(holen);
      await vi.advanceTimersByTimeAsync(2000);
      expect(senden, 'kein einziger Sicher-Aufruf').toHaveBeenCalledTimes(0);
      expect(renderGraphen(), 'kein Startgraph im Dokument').toEqual([]);
      expect(lesung.art).not.toBe('leer');
      expect(saetze).toHaveLength(1);
      const satz = saetze[0]!.satz;
      expect(satz).toContain('«Nochmals laden»');
      expect(satz).toMatch(/\bdein\b|\bDein\b|Prüfe|klick/);
      expect(satz, 'kein Pfad und kein Programmtext').not.toMatch(/\/|`|\.json|Error|\d{3}/);
      stopp();
    });
  }

  it('der Satz des Heim-PC steht nur, wenn er einer für Menschen ist', async () => {
    const lesbar = await oeffne(async () => ok(JSON.stringify({ graphen: [], satz: 'Die Datei ist beschädigt.' })));
    expect(lesbar.saetze[0]!.satz).toContain('Der Heim-PC sagt: Die Datei ist beschädigt.');
    lesbar.stopp();
    const pfad = await oeffne(async () => ok(JSON.stringify({ graphen: [], satz: 'Kann /srv/mappen/x/graph.json nicht lesen' })));
    expect(pfad.saetze[0]!.satz).not.toContain('/srv');
    pfad.stopp();
  });
});

describe('A0832 R2 (Gegenprobe «Form-Löcher»): ein Graph in der Antwort, der sich nicht legen lässt, ist «nicht lesbar»', () => {
  const LOECHER: [string, string][] = [
    ['ein Eintrag null', '{"graphen":[null],"mappe":"Probemappe"}'],
    ['ein Graph ohne Knoten und ohne Kennung', '{"graphen":[{"kind":"visgraph"}],"mappe":"Probemappe"}'],
  ];
  for (const [name, rumpf] of LOECHER) {
    it(`${name}: kein Absturz der Seite, ein Satz mit «Nochmals laden», kein Sichern, kein Startgraph`, async () => {
      const { lesung, senden, saetze, stopp } = await oeffne(async () => ok(rumpf));
      await vi.advanceTimersByTimeAsync(2000);
      expect(lesung.art).toBe('nicht_lesbar');
      expect(saetze).toHaveLength(1);
      expect(senden).toHaveBeenCalledTimes(0);
      expect(renderGraphen()).toEqual([]);
      stopp();
    });
  }
});

describe('A0832: nach dem Fehler «Nochmals laden»', () => {
  it('legt den gesicherten Graph ins Dokument, und erst danach sichert die Seite (mit Kennung und Stand)', async () => {
    let heimPc: () => Promise<Response> = async () => new Response('', { status: 503 });
    const { senden, wege, saetze, stopp } = await oeffne(() => heimPc());
    await vi.advanceTimersByTimeAsync(2000);
    expect(senden).toHaveBeenCalledTimes(0);

    heimPc = async () => ok(JSON.stringify({ graphen: [GRAPH], mappe: 'Probemappe', stand: 'stand-1' }));
    const zweite = await saetze[0]!.nochmals();
    expect(zweite).toEqual({ art: 'vorhanden', zahl: 1 });
    anfangFallsLeer();
    expect(renderGraphen().map((g) => g.id), 'der gesicherte Graph, kein Anfang daneben').toEqual(['visgraph_gesichert']);
    expect(saetze, 'kein zweiter Satz').toHaveLength(1);
    // Das Legen selbst ist kein Grund zu sichern.
    await vi.advanceTimersByTimeAsync(2000);
    expect(senden).toHaveBeenCalledTimes(0);

    // Erst eine Änderung wird gesichert — in die gelesene Mappe, auf den gelesenen Stand.
    legeGraphen([{ ...GRAPH, id: 'visgraph_neu' } as VisGraph]);
    await vi.advanceTimersByTimeAsync(1000);
    expect(senden).toHaveBeenCalledTimes(1);
    expect(wege).toEqual(['./graph?mappe=Probemappe&stand=stand-1']);
    expect((JSON.parse(senden.mock.calls[0]![0]) as { graphen: VisGraph[] }).graphen.map((g) => g.id)).toContain('visgraph_gesichert');
    stopp();
  });

  it('schlägt auch das zweite Lesen fehl: wieder ein Satz, weiter nichts gesichert', async () => {
    const { senden, saetze, stopp } = await oeffne(async () => new Response('', { status: 503 }));
    const zweite = await saetze[0]!.nochmals();
    expect(zweite.art).toBe('nicht_erreichbar');
    anfangFallsLeer();
    await vi.advanceTimersByTimeAsync(2000);
    expect(saetze).toHaveLength(2);
    expect(senden).toHaveBeenCalledTimes(0);
    expect(renderGraphen()).toEqual([]);
    stopp();
  });
});

describe('A0832: der Weg von main.tsx (angemeldetes Öffnen, dann ladeGesichertenGraph)', () => {
  afterEach(() => registriereGraphOeffnen(null));

  it('nach HTTP 503: 0 Graphen, kein Sichern, ein Satz; ohne Anmeldung nur lesen wie bisher', async () => {
    const sichern = vi.fn();
    const zeigeSatz = vi.fn();
    registriereGraphOeffnen({ sichern, zeigeSatz });
    const holen = vi.fn(async () => new Response('', { status: 503 })) as unknown as typeof fetch;
    expect(await ladeGesichertenGraph(holen)).toBe(0);
    anfangFallsLeer();
    expect(renderGraphen()).toEqual([]);
    expect(sichern).not.toHaveBeenCalled();
    expect(zeigeSatz).toHaveBeenCalledTimes(1);

    registriereGraphOeffnen(null);
    expect(await ladeGesichertenGraph(holen)).toBe(0);
    expect(zeigeSatz).toHaveBeenCalledTimes(1);
  });

  it('bestätigt leer: Sichern startet einmal, der Anfang entsteht', async () => {
    const sichern = vi.fn();
    registriereGraphOeffnen({ sichern, zeigeSatz: vi.fn() });
    expect(await ladeGesichertenGraph((async () => ok('{"graphen": []}')) as unknown as typeof fetch)).toBe(0);
    anfangFallsLeer();
    expect(sichern).toHaveBeenCalledTimes(1);
    expect(renderGraphen()).toHaveLength(1);
  });
});

describe('A0832: bleibt — die bestätigt leere Mappe (Entscheid 91)', () => {
  it('Antwort ok, graphen: [], kein satz: genau ein fertiger Anfang, und der wird gesichert', async () => {
    const { lesung, senden, saetze, stopp } = await oeffne(async () => ok(JSON.stringify({ graphen: [], mappe: 'Probemappe', stand: 's0' })));
    expect(lesung).toEqual({ art: 'leer' });
    anfangFallsLeer(); // Strict Mode ruft doppelt: weiter genau einer
    const graphen = renderGraphen();
    expect(graphen).toHaveLength(1);
    expect(graphen[0]!.nodes.map((n) => n.typ)).toEqual(
      expect.arrayContaining(['stimmung', 'prompt', 'modell', 'kamera', 'render', 'varianten', 'vergleich']),
    );
    expect(saetze).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(1000);
    expect(senden).toHaveBeenCalledTimes(1);
    expect(sicherWeg()).toBe('./graph?mappe=Probemappe&stand=neu');
    stopp();
  });

  it('ein gesicherter Graph wird gelegt, kein Anfang, kein Satz', async () => {
    const { lesung, saetze, stopp } = await oeffne(async () => ok(JSON.stringify({ graphen: [GRAPH], mappe: 'Probemappe', stand: 's1' })));
    expect(lesung).toEqual({ art: 'vorhanden', zahl: 1 });
    expect(renderGraphen().map((g) => g.id)).toEqual(['visgraph_gesichert']);
    expect(saetze).toHaveLength(0);
    stopp();
  });
});

/**
 * A0832 Runde 2 (Gegenlesen 19.12.2026, Mängel 3 bis 5). Der Weg von `main.tsx`: Öffnen angemeldet,
 * `ladeGesichertenGraph`, dazu «Nochmals laden» und der Wechsel in eine andere Mappe.
 */
const IRGENDEINE_ANTWORT = { gesichert: true, stand: 'neu' };

async function imWirt(holen: () => Promise<Response>) {
  const wege: string[] = [];
  const senden = vi.fn(async (_rumpf: string) => {
    wege.push(sicherWeg());
    return ok(JSON.stringify(IRGENDEINE_ANTWORT));
  });
  const lagen: AutosaveLage[] = [];
  const schliesse = vi.fn();
  const saetze: { satz: string; nochmals: () => Promise<GraphLesung> }[] = [];
  let ab: (() => void) | null = null;
  registriereGraphOeffnen({
    sichern: () => {
      ab = sichereBeiAenderung(senden, 1000);
    },
    meldeLage: (lage) => lagen.push(lage),
    zeigeSatz: (satz, nochmals) => saetze.push({ satz, nochmals }),
    schliesseSatz: schliesse,
  });
  await ladeGesichertenGraph(vi.fn(holen) as unknown as typeof fetch, '?mappe=Probemappe');
  anfangFallsLeer();
  return { senden, wege, lagen, schliesse, saetze, stopp: () => ab?.() };
}

const nicht503 = async () => new Response('', { status: 503 });
const zweiteMappe = (graphen: VisGraph[]) => (async () => ok(JSON.stringify({ graphen, mappe: 'Zweite', stand: 's2' }))) as unknown as typeof fetch;

describe('A0832 R2, Mangel 4: ein Wechsel der Mappe im Fehlerzustand', () => {
  afterEach(() => registriereGraphOeffnen(null));

  it('gelesen: die Seite sichert ab jetzt (in die neue Mappe), die Lage ist «gesichert», der alte Satz ist zu', async () => {
    const { senden, wege, lagen, schliesse, stopp } = await imWirt(nicht503);
    expect(lagen.at(-1)?.stand).toBe('fehler');
    const zahl = await graphDerNeuenMappe(zweiteMappe([{ ...GRAPH, id: 'visgraph_zweite' } as VisGraph]));
    expect(zahl).toBe(1);
    expect(schliesse, 'der alte Satz «Nochmals laden» verschwindet').toHaveBeenCalledTimes(1);
    expect(lagen.at(-1)).toEqual({ stand: 'gesichert', iso: null });
    await vi.advanceTimersByTimeAsync(2000);
    expect(senden, 'das Legen selbst ist kein Grund zu sichern').toHaveBeenCalledTimes(0);
    legeGraphen([{ ...GRAPH, id: 'visgraph_aenderung' } as VisGraph]);
    await vi.advanceTimersByTimeAsync(1000);
    expect(senden, 'die erste Änderung wird gesichert').toHaveBeenCalledTimes(1);
    expect(wege).toEqual(['./graph?mappe=Zweite&stand=s2']);
    stopp();
  });

  it('die neue Mappe ist bestätigt leer: der fertige Anfang entsteht und wird gesichert', async () => {
    const { senden, wege, stopp } = await imWirt(nicht503);
    expect(await graphDerNeuenMappe(zweiteMappe([]))).toBe(1);
    await vi.advanceTimersByTimeAsync(1000);
    expect(senden).toHaveBeenCalledTimes(1);
    expect(wege).toEqual(['./graph?mappe=Zweite&stand=s2']);
    stopp();
  });

  it('auch das Lesen der neuen Mappe schlägt fehl: es wird nichts gesichert, der Satz bleibt', async () => {
    const { senden, lagen, schliesse, stopp } = await imWirt(nicht503);
    await graphDerNeuenMappe((async () => new Response('', { status: 503 })) as unknown as typeof fetch);
    legeGraphen([{ ...GRAPH, id: 'visgraph_aenderung' } as VisGraph]);
    await vi.advanceTimersByTimeAsync(3000);
    expect(senden).toHaveBeenCalledTimes(0);
    expect(schliesse).not.toHaveBeenCalled();
    expect(lagen.at(-1)?.stand).toBe('fehler');
    stopp();
  });

  it('die neue Mappe antwortet «leer, aber nicht lesbar» (leere Liste mit satz): es wird nichts gesichert, der Satz bleibt', async () => {
    const { senden, lagen, schliesse, stopp } = await imWirt(nicht503);
    const unlesbar = (async () => ok(JSON.stringify({ graphen: [], mappe: 'Zweite', satz: 'Die Datei ist beschädigt.' }))) as unknown as typeof fetch;
    await graphDerNeuenMappe(unlesbar);
    legeGraphen([{ ...GRAPH, id: 'visgraph_aenderung' } as VisGraph]);
    await vi.advanceTimersByTimeAsync(3000);
    expect(senden).toHaveBeenCalledTimes(0);
    expect(schliesse).not.toHaveBeenCalled();
    expect(lagen.at(-1)?.stand).toBe('fehler');
    stopp();
  });

  it('ohne Fehler davor: der Wechsel ändert nichts an Lage und Satz (die Seite sicherte schon)', async () => {
    const { lagen, schliesse, stopp } = await imWirt(async () => ok(JSON.stringify({ graphen: [GRAPH], mappe: 'Probemappe', stand: 's1' })));
    await graphDerNeuenMappe(zweiteMappe([{ ...GRAPH, id: 'visgraph_zweite' } as VisGraph]));
    expect(lagen).toEqual([]);
    expect(schliesse).not.toHaveBeenCalled();
    stopp();
  });
});

describe('A0832 R2, Mangel 5: nach «Nochmals laden» sagt der Speichern-Kreis den richtigen Stand', () => {
  afterEach(() => registriereGraphOeffnen(null));

  it('vom Fehler zu «Gesichert», sobald der gesicherte Graph geladen ist; der Satz ist zu', async () => {
    let heimPc: () => Promise<Response> = nicht503;
    const { lagen, saetze, schliesse, stopp } = await imWirt(() => heimPc());
    expect(lagen).toEqual([{ stand: 'fehler', iso: null, grund: 'Der gesicherte Graph ist nicht geladen.' }]);
    heimPc = async () => ok(JSON.stringify({ graphen: [GRAPH], mappe: 'Probemappe', stand: 'stand-1' }));
    await saetze[0]!.nochmals();
    expect(lagen.at(-1)).toEqual({ stand: 'gesichert', iso: null });
    expect(schliesse).toHaveBeenCalledTimes(1);
    stopp();
  });

  it('ein zweiter Fehlschlag lässt den Kreis auf «fehler»', async () => {
    const { lagen, saetze, stopp } = await imWirt(nicht503);
    await saetze[0]!.nochmals();
    expect(lagen.map((l) => l.stand)).toEqual(['fehler', 'fehler']);
    stopp();
  });

  it('ohne Fehler beim Öffnen meldet die Seite dem Kreis nichts (er steht schon auf «Gesichert»)', async () => {
    const { lagen, schliesse, stopp } = await imWirt(async () => ok(JSON.stringify({ graphen: [GRAPH], mappe: 'Probemappe', stand: 's1' })));
    expect(lagen).toEqual([]);
    expect(schliesse).not.toHaveBeenCalled();
    stopp();
  });
});

describe('A0832 R2, Mangel 3: der stehende Satz bleibt kurz (er deckt «GRAPH-Insel öffnen» nicht)', () => {
  // Die Karte wächst mit dem Satz nach oben (`visbox.css`, A0468); bei 1024 x 640 reicht sie ab etwa vier
  // Zeilen über die Knöpfe der leeren Ansicht. Die Messung im Browser steht im Bildbeleg (Zentrale, anhang).
  const GRENZE = 150;
  it('beide Sätze haben höchstens 150 Zeichen, nennen Grund und nächsten Schritt', () => {
    for (const lesung of [{ art: 'nicht_erreichbar' }, { art: 'nicht_lesbar', satz: null }] as GraphLesung[]) {
      const satz = satzZurLesung(lesung);
      expect(satz.length, satz).toBeLessThanOrEqual(GRENZE);
      expect(satz).toContain('«Nochmals laden»');
      expect(satz).toMatch(/nichts wird gesichert|wird nichts gesichert/);
    }
  });
});

describe('A0832 R2: der Satz verschwindet wirklich (Meldung im DOM)', () => {
  afterEach(() => registriereGraphOeffnen(null));

  it('nach «Nochmals laden» und nach dem Wechsel der Mappe steht kein Satz mehr auf der Seite', async () => {
    (globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    const wurzel = document.createElement('div');
    document.body.appendChild(wurzel);
    const root = createRoot(wurzel);
    await act(async () => root.render(createElement(KMeldungen)));
    const steht = () => document.querySelectorAll('[data-testid="graph-nochmals-laden"]').length;
    try {
      let heimPc: () => Promise<Response> = nicht503;
      registriereGraphOeffnen({ sichern: vi.fn() });
      await act(async () => void (await ladeGesichertenGraph(vi.fn(() => heimPc()) as unknown as typeof fetch, '?mappe=Probemappe')));
      expect(steht(), 'der Satz mit «Nochmals laden» steht').toBe(1);

      // Wechsel der Mappe, gelesen: der Satz geht, ohne dass jemand klickt.
      await act(async () => void (await graphDerNeuenMappe(zweiteMappe([{ ...GRAPH, id: 'visgraph_zweite' } as VisGraph]))));
      expect(steht(), 'nach dem Wechsel kein Satz mehr').toBe(0);

      // Noch einmal: Fehler, dann «Nochmals laden» gelungen.
      registriereGraphOeffnen({ sichern: vi.fn() });
      await act(async () => void (await ladeGesichertenGraph(vi.fn(() => heimPc()) as unknown as typeof fetch, '?mappe=Probemappe')));
      expect(steht()).toBe(1);
      heimPc = async () => ok(JSON.stringify({ graphen: [GRAPH], mappe: 'Probemappe', stand: 'stand-1' }));
      await act(async () => {
        document.querySelector<HTMLButtonElement>('[data-testid="graph-nochmals-laden"]')!.click();
      });
      expect(steht(), 'nach «Nochmals laden» kein Satz mehr').toBe(0);
    } finally {
      await act(async () => root.unmount());
      wurzel.remove();
    }
  });
});
