// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, describe, expect, it } from 'vitest';
import { LotText } from '../src/kopf';

/**
 * VISBOX-EIGEN (A1551, Satz 5): Lots Antwort erscheint lesbar, und nichts daraus wird ausgeführt.
 */

(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
function zeichne(text: string): HTMLElement {
  const halter = document.createElement('div');
  document.body.appendChild(halter);
  root = createRoot(halter);
  act(() => root!.render(<LotText text={text} />));
  return halter.querySelector<HTMLElement>('.lot-text')!;
}
afterEach(() => {
  act(() => root?.unmount());
  document.body.replaceChildren();
});

const ERLAUBT = new Set(['P', 'STRONG', 'EM', 'CODE', 'PRE', 'UL', 'OL', 'LI']);

describe('lesbar', () => {
  it.each([
    ['Das ist **fett**.', '<p>Das ist <strong>fett</strong>.</p>'],
    ['Das **geht über\nzwei Zeilen** weiter.', '<p>Das <strong>geht über\nzwei Zeilen</strong> weiter.</p>'],
    ['- **a\n  b** c\n- d', '<ul><li><strong>a\nb</strong> c</li><li>d</li></ul>'],
    ['***beides*** und **A**', '<p><strong><em>beides</em></strong> und <strong>A</strong></p>'],
    ['Ein **offenes\n\nund zu** Ende', '<p>Ein **offenes</p><p>und zu** Ende</p>'],
    ['Eins.\n\nZwei.', '<p>Eins.</p><p>Zwei.</p>'],
    ['Eins\nzwei', '<p>Eins\nzwei</p>'],
    ['Drei:\n- a\n- **b**', '<p>Drei:</p><ul><li>a</li><li><strong>b</strong></li></ul>'],
    ['- a\n  - b\n- c', '<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul>'],
    ['3. a\n4. b', '<ol><li value="3">a</li><li value="4">b</li></ol>'],
    ['1. a\n\n2. b', '<ol><li value="1">a</li><li value="2">b</li></ol>'],
    ['## Titel ##\nText', '<p><strong>Titel</strong></p><p>Text</p>'],
    ['### Titel\nText', '<p><strong>Titel</strong></p><p>Text</p>'],
    ['*schräg* und `n2`', '<p><em>schräg</em> und <code>n2</code></p>'],
    ['```\n**roh**\n```', '<pre>**roh**</pre>'],
  ])('%j', (text, html) => expect(zeichne(text).innerHTML).toBe(html));

  it.each(['2 * 3 * 4', 'vis_node_setzen', 'offen **ohne Ende', '- ', '**', ''])('ohne Gegenstück bleibt %j stehen', (text) => {
    expect(zeichne(text).textContent).toBe(text.trimEnd());
  });
});

describe('nichts wird ausgeführt', () => {
  const ANGRIFFE = [
    '<script>window.__a1551 = 1</script>',
    '<img src=x onerror="window.__a1551 = 1">',
    '<svg onload="window.__a1551 = 1"><circle/></svg>',
    '<iframe srcdoc="<script>parent.__a1551 = 1</script>"></iframe>',
    '[Hier](javascript:window.__a1551=1)',
    '![Bild](https://fremd.example/x.png)',
    '<a href="https://fremd.example">Link</a>',
    '<style>body{display:none}</style>',
  ];
  const HUELLEN: [string, (a: string) => string][] = [
    ['blank', (a) => a],
    ['fett', (a) => `**${a}**`],
    ['drei Sterne', (a) => `***${a}***`],
    ['fett über den Umbruch', (a) => `**vor\n${a}\nnach**`],
    ['Listenpunkt', (a) => `- ${a}\n  - ${a}`],
    ['Titel', (a) => `# ${a}`],
    ['Code', (a) => `\`${a}\``],
    ['Block', (a) => '```\n' + a + '\n```'],
  ];
  it.each(ANGRIFFE.flatMap((a) => HUELLEN.map(([name, h]) => [name, a, h(a)] as const)))('%s: %s', (_name, angriff, text) => {
    const feld = zeichne(text);
    for (const e of feld.querySelectorAll('*')) {
      expect(ERLAUBT.has(e.tagName), e.tagName).toBe(true);
      expect(e.getAttributeNames().filter((n) => n !== 'value')).toEqual([]);
    }
    expect(feld.textContent).toContain(angriff);
    expect((window as unknown as { __a1551?: number }).__a1551).toBeUndefined();
  });

  it('eine bösartig lange Zeile hält das Feld nicht auf', () => {
    const beginn = performance.now();
    for (const text of [`# x${' '.repeat(3000)}y`, '**a'.repeat(1500), '***a\n'.repeat(1500), '*'.repeat(4000), '_a '.repeat(1500), '`'.repeat(4000), '  - a\n'.repeat(1500)]) {
      const feld = zeichne(text);
      expect(feld).toBeTruthy();
      act(() => root!.unmount());
    }
    expect(performance.now() - beginn).toBeLessThan(2000);
  });
});
