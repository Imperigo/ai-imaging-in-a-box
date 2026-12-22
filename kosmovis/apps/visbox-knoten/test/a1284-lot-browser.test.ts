// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { execute, History, KosmoDoc, type VisGraph } from '@kosmo/kernel';
import { useProject } from '../../kosmo-orbit/src/state/project-store';
import { setzeModusVonApp } from '../../kosmo-orbit/src/state/kosmo-coop';
import { useVisRuntime } from '../../kosmo-orbit/src/modules/vis/vis-runtime';
import { entscheide, leereKiZustand, offeneVorschlaege } from '../../kosmo-orbit/src/modules/vis/ki-werkzeuge';
import { _setzeGespraechZurueck, sendeAnKosmo, useKosmoGespraech, zeigeKosmo } from '../../kosmo-orbit/src/shell/kosmo-gespraech';
import { setzeGraphMappe } from '../src/graph-sichern';
import { haengeKiAn } from '../src/ki-wirt';
import { haengeWirtAn } from '../src/wirt-bruecke';
import {
  alsVerlauf,
  FRIST_STAND_MS,
  haengeBrowserAssistentAn,
  laenge,
  NACHRICHT_HOECHSTENS,
  SATZ_HEIM_STUMM,
  SATZ_KARTEN_VERWORFEN,
  SATZ_KEINE_ANTWORT,
  SATZ_MAPPE_GEWECHSELT,
  SATZ_OHNE_TEXT,
  SATZ_UNLESBAR,
  STAND_ALLE_MS,
  VERLAUF_HOECHSTENS,
  VERLAUF_TEXT_HOECHSTENS,
  WEG_ASSISTENT,
  WEG_HEIM,
} from '../src/assistent-browser';

/**
 * VISBOX-EIGEN (A1284): die Regeln des Gesprächs, wenn im Browser keine App da ist. Der Heim-PC ist
 * hier ein Stellvertreter (`holen`); jede Antwort auf eine Frage gibt die Probe selbst frei.
 */

interface Anfrage {
  rumpf: Record<string, unknown>;
  antworte: (rumpf: unknown, status?: number) => Promise<void>;
  brichAb: () => Promise<void>;
}

let graphId = '';
let nodeId = '';
let fragen: Anfrage[] = [];
let standFragen = 0;
let heim: (abbruch?: AbortSignal | null) => Promise<Response>;
let ab: (() => void)[] = [];

const g = () => useKosmoGespraech.getState();
const graph = () => useProject.getState().doc.get<VisGraph>(graphId)!;
const ruhe = async () => {
  for (let i = 0; i < 20; i += 1) await Promise.resolve();
};
const json = (wert: unknown, status = 200) => new Response(JSON.stringify(wert), { status });
const BEREIT = { assistent: { stand: 'bereit', modell: 'qwen3:14b', satz: 'Der Assistent ist bereit.' } };
const schiebe = (x: number) => ({ werkzeug: 'vis_nodeSchieben', argumente: { graphId, nodeId, x, y: 0 } });

const holen = ((ziel: string, wie?: RequestInit) => {
  if (ziel === WEG_HEIM) {
    standFragen += 1;
    return heim(wie?.signal);
  }
  expect(ziel).toBe(WEG_ASSISTENT);
  return new Promise<Response>((ja, nein) => {
    fragen.push({
      rumpf: JSON.parse(String(wie!.body)) as Record<string, unknown>,
      antworte: async (rumpf, status = 200) => {
        ja(json(rumpf, status));
        await vi.waitFor(() => undefined);
        await ruhe();
      },
      brichAb: async () => {
        nein(new TypeError('Failed to fetch'));
        await ruhe();
      },
    });
  });
}) as typeof fetch;

async function haengeAn(bote: { postMessage(n: unknown): void } | null = null): Promise<void> {
  const fenster = window as unknown as { webkit?: unknown };
  if (bote) fenster.webkit = { messageHandlers: { visboxWirt: bote } };
  else delete fenster.webkit;
  ab.push(haengeKiAn(window), haengeWirtAn(window), haengeBrowserAssistentAn(window, { holen, aufDemServer: true }));
  zeigeKosmo('gross');
  await ruhe();
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  leereKiZustand();
  _setzeGespraechZurueck();
  setzeModusVonApp('karte');
  setzeGraphMappe('haus-a');
  const doc = new KosmoDoc();
  graphId = (execute(doc, 'vis.graphErstellen', { name: 'Probe' }).patches[0] as { id: string }).id;
  execute(doc, 'vis.nodeSetzen', { graphId, typ: 'modell', x: 0, y: 0 });
  nodeId = doc.get<VisGraph>(graphId)!.nodes[0]!.id;
  useProject.setState({ doc, history: new History(), journal: [], revision: 0, activeStoreyId: null, selection: [] } as never);
  useVisRuntime.setState({ aktiverGraphId: graphId, laeufe: {} });
  fragen = [];
  standFragen = 0;
  heim = async () => json(BEREIT);
});

afterEach(() => {
  ab.reverse().forEach((f) => f());
  ab = [];
  document.body.replaceChildren();
  delete (window as unknown as { webkit?: unknown }).webkit;
  leereKiZustand();
  vi.useRealTimers();
});

describe('die Regeln des Gesprächs', () => {
  it('beantwortet eine Frage, schickt die Werkzeuge mit und die nächste mit Verlauf', async () => {
    await haengeAn();
    expect(g()).toMatchObject({ motor: true, stand: 'bereit', modell: 'qwen3:14b', feldSatz: null });
    sendeAnKosmo('  Was steht hier?  ');
    expect(g()).toMatchObject({ wartet: true, beitraege: [{ von: 'mensch', text: 'Was steht hier?' }], feld: { text: '' } });
    expect(fragen[0]!.rumpf['verlauf']).toEqual([]);
    const namen = (fragen[0]!.rumpf['werkzeuge'] as { name: string }[]).map((w) => w.name);
    expect(namen).toContain('graph_lesen');
    expect(namen.filter((n) => n.startsWith('visbox_'))).toEqual([]);
    expect(Object.keys(fragen[0]!.rumpf)).not.toContain('ordner');
    await fragen[0]!.antworte({ antwort: 'Ein Modell.' });
    expect(g()).toMatchObject({ wartet: false, hinweis: null });
    sendeAnKosmo('Und sonst?');
    expect(fragen[1]!.rumpf['verlauf']).toEqual([
      { von: 'mensch', text: 'Was steht hier?' },
      { von: 'assistent', text: 'Ein Modell.' },
    ]);
  });

  it('solange eine Frage unterwegs ist, geht keine zweite hinaus', async () => {
    await haengeAn();
    sendeAnKosmo('Erste');
    sendeAnKosmo('Zweite');
    await ruhe();
    expect(fragen).toHaveLength(1);
    await fragen[0]!.antworte({ antwort: 'Ja.' });
    expect(g().beitraege.map((b) => b.text)).toEqual(['Erste', 'Ja.']);
    sendeAnKosmo('Dritte');
    expect(fragen).toHaveLength(2);
  });

  it.each([
    ['abgewiesen (400)', (f: Anfrage) => f.antworte({ fehler: 'Gerade rechnet ein Bild.' }, 400), 'Gerade rechnet ein Bild.'],
    ['Ollama aus (503)', (f: Anfrage) => f.antworte({ fehler: 'Ollama antwortet nicht.' }, 503), 'Ollama antwortet nicht.'],
    ['keine Antwort', (f: Anfrage) => f.brichAb(), SATZ_KEINE_ANTWORT],
    ['Schritte in falscher Form', (f: Anfrage) => f.antworte({ antwort: '', schritte_offen: [{ nichts: 1 }] }), SATZ_UNLESBAR],
    ['kein Objekt', (f: Anfrage) => f.antworte([1]), SATZ_UNLESBAR],
  ])('%s: nicht im Verlauf, der Text liegt wieder im Feld, der Satz steht als Hinweis', async (_, tu, satz) => {
    await haengeAn();
    sendeAnKosmo('Meine Frage');
    const nummer = g().feld!.nummer;
    await tu(fragen[0]!);
    expect(g()).toMatchObject({ wartet: false, beitraege: [], hinweis: satz, feld: { nummer: nummer + 1, text: 'Meine Frage' } });
    sendeAnKosmo('Neu');
    expect(fragen[1]!.rumpf['verlauf']).toEqual([]);
  });

  it('eine zu lange Frage geht nicht hinaus; gezählt wird in Unicode-Zeichen wie am Heim-PC', async () => {
    await haengeAn();
    sendeAnKosmo('a'.repeat(NACHRICHT_HOECHSTENS + 1));
    expect(fragen).toHaveLength(0);
    expect(g()).toMatchObject({ wartet: false, feld: null, beitraege: [] });
    expect(g().hinweis).toContain(`(jetzt ${NACHRICHT_HOECHSTENS + 1})`);
    sendeAnKosmo('   ');
    expect(fragen).toHaveLength(0);
    sendeAnKosmo('😀'.repeat(NACHRICHT_HOECHSTENS));
    expect(fragen).toHaveLength(1);
  });

  it('der Verlauf trägt höchstens die erlaubte Zahl, ein zu langer Beitrag wird gekürzt', () => {
    const raus = alsVerlauf(Array.from({ length: 50 }, (_, i) => ({ von: 'assistent' as const, text: i === 49 ? '😀'.repeat(5000) : String(i) })));
    expect(raus).toHaveLength(VERLAUF_HOECHSTENS);
    expect(raus[0]!.text).toBe('10');
    expect(laenge(raus.at(-1)!.text)).toBe(VERLAUF_TEXT_HOECHSTENS);
    expect(raus.at(-1)!.text.endsWith('😀…')).toBe(true);
  });

  it('eine Antwort ohne Text wird ein Satz statt einer leeren Blase', async () => {
    await haengeAn();
    sendeAnKosmo('Hallo');
    await fragen[0]!.antworte({ antwort: '  ' });
    expect(g().beitraege.at(-1)!.text).toBe(SATZ_OHNE_TEXT);
  });
});

describe('eine Frage scheitert (A1287)', () => {
  /** Das Eingabefeld von `KosmoPanel`: Es nimmt die Frage nur zurück, wenn nichts anderes darin steht. */
  const feld = (text: string) => {
    const e = document.createElement('textarea');
    e.dataset['testid'] = 'kosmo-input';
    e.value = text;
    document.body.append(e);
    return e;
  };

  it.each([
    ['keine Antwort', (f: Anfrage) => f.brichAb(), 'Der Heim-PC antwortete nicht.'],
    ['Satz des Servers', (f: Anfrage) => f.antworte({ fehler: 'Gerade rechnet ein Bild.' }, 400), 'Gerade rechnet ein Bild.'],
  ])('%s, inzwischen weitergetippt: die Frage steht im Hinweis, und er behauptet nicht, sie liege im Feld', async (_, tu, anfang) => {
    await haengeAn();
    sendeAnKosmo('Meine Frage');
    feld('Ein neuer Gedanke');
    await tu(fragen[0]!);
    expect(g().hinweis).toBe(`${anfang} Im Feld steht, was du inzwischen geschrieben hast. Deine Frage war: «Meine Frage»`);
  });

  it('auch wenn das Feld inzwischen gesperrt ist, zählt, was zuletzt darin stand', async () => {
    await haengeAn();
    const e = feld('');
    sendeAnKosmo('Meine Frage');
    e.value = 'Ein neuer Gedanke';
    e.dispatchEvent(new Event('input', { bubbles: true }));
    e.remove();
    await fragen[0]!.brichAb();
    expect(g().hinweis).toContain('«Meine Frage»');
    // Die nächste Frage beginnt wieder mit leerem Feld.
    sendeAnKosmo('Zweite');
    await fragen[1]!.brichAb();
    expect(g().hinweis).toBe(SATZ_KEINE_ANTWORT);
  });

  it.each([['leer', '  '], ['mit derselben Frage', 'Meine Frage']])('Feld %s: es bleibt beim Satz', async (_, text) => {
    await haengeAn();
    sendeAnKosmo('Meine Frage');
    feld(text);
    await fragen[0]!.brichAb();
    expect(g().hinweis).toBe(SATZ_KEINE_ANTWORT);
  });

  it('lag schon ein Vorschlag vor, sagt es der Hinweis mit der Kennung der Karte', async () => {
    await haengeAn();
    sendeAnKosmo('Schieb ihn');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [schiebe(500)] });
    const kennung = offeneVorschlaege()[0]!.kennung;
    await fragen[1]!.brichAb();
    expect(g().hinweis).toBe(`${SATZ_KEINE_ANTWORT} Aus dieser Frage liegt schon ein Vorschlag als Karte vor (${kennung}). Entscheide zuerst darüber, sonst kommt er beim erneuten Senden doppelt.`);
  });

  it('ist die Karte schon entschieden, wird sie nicht mehr genannt', async () => {
    await haengeAn();
    sendeAnKosmo('Schieb ihn');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [schiebe(500)] });
    entscheide(offeneVorschlaege()[0]!.kennung, false);
    await fragen[1]!.brichAb();
    expect(g().hinweis).toBe(SATZ_KEINE_ANTWORT);
  });

  it('«Coop»: ein schon ausgeführter Schritt wird genannt, blosses Lesen nicht', async () => {
    await haengeAn();
    setzeModusVonApp('coop');
    sendeAnKosmo('Schieb ihn');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [{ werkzeug: 'graph_lesen', argumente: {} }] });
    await fragen[1]!.brichAb();
    expect(g().hinweis).toBe(SATZ_KEINE_ANTWORT);
    sendeAnKosmo('Schieb ihn');
    await fragen[2]!.antworte({ antwort: '', schritte_offen: [schiebe(700)] });
    await fragen[3]!.brichAb();
    expect(g().hinweis).toBe(`${SATZ_KEINE_ANTWORT} Aus dieser Frage ist schon etwas geändert; beim erneuten Senden geschieht es noch einmal.`);
  });
});

describe('die Schritte in der Knotenansicht', () => {
  it('«Karte»: der Vorschlag liegt, der Graph bleibt; das Ergebnis geht mit derselben Frage weiter', async () => {
    await haengeAn();
    sendeAnKosmo('Schieb ihn');
    await fragen[0]!.antworte({ antwort: 'Ich rücke ihn.', schritte_offen: [schiebe(500)] });
    expect(offeneVorschlaege()).toHaveLength(1);
    const kennung = offeneVorschlaege()[0]!.kennung;
    expect(kennung).toMatch(/^A-\d+$/);
    expect(offeneVorschlaege()[0]!.urheber).toBe('assistent');
    expect(graph().nodes[0]!.x).toBe(0);
    expect(g()).toMatchObject({ wartet: true, hinweis: 'Ich rücke ihn.' });
    const { schritte, ...rest } = fragen[1]!.rumpf;
    expect(rest).toEqual(fragen[0]!.rumpf);
    expect(schritte).toEqual([{ ...schiebe(500), ergebnis: expect.stringContaining(`VORSCHLAG ${kennung} liegt als Karte beim Architekten: `) }]);
    await fragen[1]!.antworte({ antwort: 'Liegt bei dir.' });
    entscheide(kennung, true);
    expect(graph().nodes[0]!.x).toBe(500);
  });

  it('«Coop» ändert sofort; «Voll» legt ein Rendern trotzdem als Karte vor', async () => {
    await haengeAn();
    setzeModusVonApp('coop');
    sendeAnKosmo('Schieb ihn');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [schiebe(700)] });
    expect(graph().nodes[0]!.x).toBe(700);
    expect(offeneVorschlaege()).toHaveLength(0);
    await fragen[1]!.antworte({ antwort: 'Getan.' });
    setzeModusVonApp('voll');
    const render = execute(useProject.getState().doc, 'vis.nodeSetzen', { graphId, typ: 'render', x: 300, y: 0 });
    expect(render.patches).not.toHaveLength(0);
    const renderId = graph().nodes.at(-1)!.id;
    sendeAnKosmo('Render die Grundlage');
    await fragen[2]!.antworte({ antwort: '', schritte_offen: [{ werkzeug: 'vis_grundlage', argumente: { graphId, nodeId: renderId } }] });
    const ergebnis = String((fragen[3]!.rumpf['schritte'] as { ergebnis: string }[])[0]!.ergebnis);
    expect(ergebnis).toContain('liegt als Karte');
    expect(offeneVorschlaege()[0]!.art).toBe('rendern');
  });

  it('ein unbekanntes Werkzeug wird ein Ergebnis an das Modell, kein Absturz', async () => {
    await haengeAn();
    sendeAnKosmo('Hm');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [{ werkzeug: 'visbox_maus', argumente: null }] });
    expect(String((fragen[1]!.rumpf['schritte'] as { ergebnis: string }[])[0]!.ergebnis)).toMatch(/^FEHLER: /);
  });

  it('«Anwenden», das nicht mehr geht, sagt es im Feld', async () => {
    await haengeAn();
    sendeAnKosmo('Schieb ihn');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [schiebe(500)] });
    await fragen[1]!.antworte({ antwort: 'Liegt bei dir.' });
    execute(useProject.getState().doc, 'vis.nodeLoeschen', { graphId, nodeId });
    entscheide(offeneVorschlaege()[0]!.kennung, true);
    expect(g().hinweis).toMatch(/^FEHLGESCHLAGEN: .*nichts wurde geändert/);
  });
});

describe('die Mappe wechselt', () => {
  const wechsle = (kennung: string) => {
    setzeGraphMappe(kennung);
    useProject.setState((s) => ({ revision: s.revision + 1 }));
  };

  it('während der Frage: kein weiterer Schritt, ein Satz, der Text liegt wieder im Feld', async () => {
    await haengeAn();
    sendeAnKosmo('Schieb ihn');
    wechsle('haus-b');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [schiebe(500)] });
    expect(offeneVorschlaege()).toHaveLength(0);
    expect(graph().nodes[0]!.x).toBe(0);
    expect(fragen).toHaveLength(1);
    expect(g()).toMatchObject({ wartet: false, beitraege: [], hinweis: SATZ_MAPPE_GEWECHSELT, feld: { text: 'Schieb ihn' } });
  });

  it('auch hin und zurück während einer Frage ist ein Wechsel', async () => {
    await haengeAn();
    sendeAnKosmo('Schieb ihn');
    wechsle('haus-b');
    wechsle('haus-a');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [schiebe(500)] });
    expect(offeneVorschlaege()).toHaveLength(0);
    expect(g().hinweis).toBe(SATZ_MAPPE_GEWECHSELT);
  });

  it('nach einem ersten Schritt: dessen Karte fällt weg, der zweite läuft nicht', async () => {
    await haengeAn();
    sendeAnKosmo('Schieb ihn');
    await fragen[0]!.antworte({ antwort: '', schritte_offen: [schiebe(500)] });
    expect(offeneVorschlaege()).toHaveLength(1);
    wechsle('haus-b');
    expect(offeneVorschlaege()).toHaveLength(0);
    expect(g().hinweis).toBe(SATZ_KARTEN_VERWORFEN);
    await fragen[1]!.antworte({ antwort: '', schritte_offen: [schiebe(600)] });
    expect(offeneVorschlaege()).toHaveLength(0);
    expect(fragen).toHaveLength(2);
    expect(g().hinweis).toBe(SATZ_MAPPE_GEWECHSELT);
  });

  it('danach geht der Verlauf der alten Mappe nicht mehr mit, steht aber weiter da', async () => {
    await haengeAn();
    sendeAnKosmo('Alt');
    await fragen[0]!.antworte({ antwort: 'Alte Antwort' });
    wechsle('haus-b');
    sendeAnKosmo('Neu');
    expect(fragen[1]!.rumpf['verlauf']).toEqual([]);
    expect(g().beitraege.map((b) => b.text)).toEqual(['Alt', 'Alte Antwort', 'Neu']);
  });
});

describe('der Stand am Heim-PC', () => {
  it('«fehlt» zeigt den Satz statt des Felds; ist das Modell da, kommt das Feld von selbst', async () => {
    heim = async () => json({ assistent: { stand: 'fehlt', modell: 'qwen3:14b', satz: 'Es fehlt (ollama pull qwen3:14b).' } });
    await haengeAn();
    expect(g()).toMatchObject({ stand: 'fehlt', feldSatz: 'Es fehlt (ollama pull qwen3:14b).' });
    heim = async () => json(BEREIT);
    await vi.advanceTimersByTimeAsync(STAND_ALLE_MS);
    expect(g()).toMatchObject({ stand: 'bereit', feldSatz: null });
  });

  it.each([
    ['ohne Antwort', () => Promise.reject(new TypeError('weg')), SATZ_HEIM_STUMM],
    ['Fehlerseite', async () => new Response('<html>', { status: 502 }), SATZ_HEIM_STUMM],
    ['ohne das Feld «assistent»', async () => json({}), SATZ_HEIM_STUMM],
    ['Satz des Servers', async () => json({ fehler: 'Bitte anmelden.' }, 401), 'Bitte anmelden.'],
  ])('%s: ein Satz, kein Feld, und es wird weiter nachgesehen', async (_, antwort, satz) => {
    heim = antwort as () => Promise<Response>;
    await haengeAn();
    expect(g()).toMatchObject({ stand: null, feldSatz: satz });
    heim = async () => json(BEREIT);
    await vi.advanceTimersByTimeAsync(STAND_ALLE_MS);
    expect(g().feldSatz).toBeNull();
  });

  it.each([[9_000, true], [FRIST_STAND_MS + 1_000, false]])('kommt der Stand erst nach %i ms, steht das Eingabefeld: %s', async (dauer, da) => {
    heim = (abbruch) => new Promise<Response>((ja, nein) => {
      setTimeout(() => ja(json(BEREIT)), dauer);
      abbruch!.addEventListener('abort', () => nein(new DOMException('zu spät', 'AbortError')));
    });
    await haengeAn();
    await vi.advanceTimersByTimeAsync(dauer);
    expect(g().feldSatz).toBe(da ? null : SATZ_HEIM_STUMM);
    expect(FRIST_STAND_MS).toBe(12_000);
  });

  it('bei geschlossenem Feld wird der Heim-PC nicht gefragt', async () => {
    await haengeAn();
    zeigeKosmo('zu');
    await vi.advanceTimersByTimeAsync(STAND_ALLE_MS);
    const bisher = standFragen;
    await vi.advanceTimersByTimeAsync(10 * STAND_ALLE_MS);
    expect(standFragen).toBe(bisher);
    zeigeKosmo('gross');
    await ruhe();
    expect(standFragen).toBe(bisher + 1);
  });
});

describe('mit der Mac-App', () => {
  it('führt weiter die App das Gespräch: das Modul meldet sich nicht an und fragt den Server nicht', async () => {
    const gesendet: Record<string, unknown>[] = [];
    await haengeAn({ postMessage: (n) => void gesendet.push(n as Record<string, unknown>) });
    sendeAnKosmo('An die App');
    await vi.advanceTimersByTimeAsync(3 * STAND_ALLE_MS);
    expect(gesendet.at(-1)).toEqual({ art: 'assistent', tat: 'frage', text: 'An die App' });
    expect(fragen).toHaveLength(0);
    expect(standFragen).toBe(0);
    expect(g().feldSatz).toBeNull();
  });

  it('ausserhalb des Visbox-Servers (Entwicklungsserver) bleibt es beim Satz ohne App', async () => {
    ab.push(haengeWirtAn(window), haengeBrowserAssistentAn(window, { holen }));
    zeigeKosmo('gross');
    await ruhe();
    expect(g().motor).toBe(false);
    expect(standFragen).toBe(0);
  });
});
