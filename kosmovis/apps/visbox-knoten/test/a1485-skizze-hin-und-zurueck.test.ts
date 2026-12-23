// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { aktualisiereSkizzen, holeSkizzenBild, registriereSkizzenQuelle, skizzenStand } from '../../kosmo-orbit/src/modules/vis/skizze-quelle';

afterEach(() => {
  registriereSkizzenQuelle(null);
  vi.unstubAllGlobals();
});

// A1485: Die Datei wechselt, während das Bild geholt wird, und danach zurück. Der Server gibt das neuere
// heraus und sagt es dazu; unter der alten Adresse darf es nicht stehen bleiben.
it.each([
  ['C', 'A', 'B', 'A'],
  ['A', 'D', 'B', 'A'],
])('da steht %s, die Liste nennt %s, geholt wird %s, zuletzt liegt %s da', async (vorher, genannt, dazwischen, zuletzt) => {
  let datei = vorher;
  let stand = '';
  const geholt: string[] = [];
  vi.stubGlobal('fetch', async (adresse: string) => {
    geholt.push(adresse);
    const neuer = !adresse.endsWith(`=${datei}`);
    return { ok: true, headers: new Headers(neuer ? { 'X-Bild-Neuer': '1' } : {}), blob: async () => new Blob([datei]) };
  });
  registriereSkizzenQuelle({
    liste: async () => {
      stand = datei;
      return [{ name: 'a.png' } as never];
    },
    bildUrl: (name) => `./skizze?name=${name}&stand=${stand}`,
  });
  const bild = () => atob(skizzenStand().bilder['a.png']!.split(',')[1]!);
  await aktualisiereSkizzen();
  await holeSkizzenBild('a.png');
  expect(bild()).toBe(vorher);
  stand = genannt;
  datei = dazwischen;
  await holeSkizzenBild('a.png');
  expect(bild()).toBe(dazwischen);
  datei = zuletzt;
  await aktualisiereSkizzen();
  await holeSkizzenBild('a.png');
  expect(bild()).toBe(zuletzt);
  const anfragen = geholt.length;
  await aktualisiereSkizzen();
  await holeSkizzenBild('a.png');
  expect(geholt.length).toBe(anfragen); // unverändert: nichts wird noch einmal geholt
});
