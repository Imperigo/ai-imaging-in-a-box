import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { RenderScene } from '@kosmo/contracts';

/** A1420: eine Textur je Materialname, neben den fünf Arten. */
const roh = JSON.parse(readFileSync(fileURLToPath(new URL(
  '../../../packages/kosmo-contracts/test/fixtures/kv-materialien.json', import.meta.url)), 'utf8')) as {
  scene: { render: Record<string, unknown> };
};
const mit = (materialien: unknown) =>
  RenderScene.safeParse({ out: '', ...roh.scene, render: { ...roh.scene.render, materialien } });

describe('render.materialien.je_material', () => {
  it('nimmt Namen aus der Datei, allein und neben den Arten', () => {
    const wahl = { je_material: { 'Beton C30/37 + Dämmung': { id: 'fichte', massstab_m: 2 } } };
    const r = mit({ dach: { id: 'klinker' }, ...wahl });
    expect(r.success && r.data.render.materialien?.je_material).toEqual(wahl.je_material);
    expect(mit(wahl).success).toBe(true);
  });
  it('weist einen leeren Block und eine falsche Wahl ab', () => {
    for (const je_material of [{}, { '': { id: 'fichte' } }, { Holz: { id: 'Gross' } }, { Holz: { id: 'fichte', massstab_m: 99 } }]) {
      expect(mit({ je_material }).success, JSON.stringify(je_material)).toBe(false);
    }
  });
  it('lässt eine Bestellung ohne das Feld, wie sie ist', () => {
    const r = RenderScene.safeParse({ out: '', ...roh.scene });
    expect(r.success && Object.keys(r.data.render.materialien ?? {})).not.toContain('je_material');
  });
});
