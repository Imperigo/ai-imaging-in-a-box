/**
 * DIE MATERIALIEN DES MODELLS BEIM NAMEN (Visbox A1425, 22.12.2026; der Rechenweg ist A1420).
 *
 * Anlass: Zwei von drei eigenen Projekten bestehen fast nur aus Proxys und tragen 82 und 41
 * Materialnamen. Je Bauteil-Art gab es dort eine einzige Textur fürs ganze Haus. Der Knoten
 * «Oberfläche» zeigt darum die Namen und belegt sie einzeln: `render.materialien.je_material`.
 *
 * Reihenfolge am Bildrechner: Material beim Namen, dann Bauteil-Art, dann was in der Datei steht.
 * Damit der Knoten VOR dem Rechnen sagt, was gilt, stehen hier dieselben Regeln wie in
 * `aiimaging.materialwahl` und `aiimaging.maske` (Art, Gelände, Glas, benanntes Material). Eine
 * gemeinsame Fall-Liste hält beide gleich (`tests/test_a1425_materialknoten.py` in der Visbox).
 *
 * KosmoOrbit schickt einen Entwurf mit Räumen als IFC, sonst als glb. Beide Dateien sind hier zu lesen:
 * Aus der IFC entstehen dieselben Knoten, die der Umwandler der Visbox (`ifc_to_glb_runner`) daraus macht.
 *
 * Nicht von hier aus zu sehen: Gelände, das der Bildrechner nur an seiner FORM erkennt. Das steht
 * nach dem Rechnen im Ergebnis (`angewandt.materialien_je_name.nur_am_gelaende`).
 */

export type ModellArt = 'fassade' | 'dach' | 'fenster' | 'boden' | 'uebrige' | 'gelaende';
export type ArtHerkunft = 'gelaende' | 'kind' | 'ifc' | 'name' | 'unbestimmt';

const KIND_ZU_ART: Readonly<Record<string, ModellArt>> = {
  wall: 'fassade', roof: 'dach', dachfenster: 'fenster', opening: 'fenster', slab: 'boden', ramp: 'boden',
  terrain: 'gelaende', gelaendeflaeche: 'gelaende',
  stair: 'uebrige', column: 'uebrige', beam: 'uebrige', gelaender: 'uebrige', furniture: 'uebrige',
  lift: 'uebrige', zonentuer: 'uebrige', leuchte: 'uebrige', assembly: 'uebrige',
};
const IFC_ZU_ART: Readonly<Record<string, ModellArt>> = {
  IfcWall: 'fassade', IfcWallStandardCase: 'fassade', IfcCurtainWall: 'fassade', IfcPlate: 'fassade',
  IfcRoof: 'dach', IfcSlab: 'boden', IfcWindow: 'fenster', IfcDoor: 'uebrige', IfcCovering: 'uebrige',
  IfcStair: 'uebrige', IfcStairFlight: 'uebrige', IfcRamp: 'boden', IfcRampFlight: 'boden',
  IfcRailing: 'uebrige', IfcColumn: 'uebrige', IfcBeam: 'uebrige', IfcMember: 'uebrige',
  IfcFooting: 'uebrige', IfcFurnishingElement: 'uebrige', IfcBuildingElementProxy: 'uebrige',
  IfcSite: 'gelaende', IfcGeographicElement: 'gelaende',
};
const NAME_ZU_ART: readonly (readonly [ModellArt, readonly string[]])[] = [
  ['fenster', ['fenster', 'window', 'verglasung', 'glazing']],
  ['dach', ['dach', 'roof']],
  ['fassade', ['fassade', 'facade', 'wand', 'wall']],
  ['boden', ['bodenplatte', 'geschossdecke', 'floor', 'slab']],
];
const NAME_OEFFNUNG = ['öffnung', 'oeffnung', 'opening'];
const NAME_TUER = ['tür', 'tuer', 'door'];
const DACH_TYPEN = ['ROOF', 'ROOFING'];
const IFC_PRAEFIX = /^(Ifc[A-Z][A-Za-z0-9]*)_/;
const GELAENDE_GANZ = ['boden_platte', 'gelaende', 'gelände', 'terrain'];
const GELAENDE_WOERTER = ['gelaende', 'gelände', 'terrain', 'site', 'toposolid', 'gelaendeflaeche'];
const NAMENLOS =
  /^(?:|material|mat|default[\p{L}\p{N}_]*|standard[\p{L}\p{N}_]*|lambert\p{Nd}*|blinn\p{Nd}*|phong\p{Nd}*|none|untitled|unnamed|ohne[ _-]?name|kein[ _-]?material|white|weiss|grey|gray|grau)(?:[ ._#-]*\p{Nd}+)?$/iu;
const KEIN_GLAS =
  /(?:glas|glass)[ -]?(?:woll|wool|faser|fiber|fibre|vlies|gewebe|fleece)[\p{L}\p{N}_]*|(?:schaum|foam|zell)[ -]?glas+[\p{L}\p{N}_]*|fib(?:er|re)[ -]?glas+[\p{L}\p{N}_]*/gu;
const GLAS_WOERTER = ['glas', 'glass', 'verglasung', 'glazing'];

export function istGelaendeName(name: string): boolean {
  const n = name.trim().toLowerCase();
  return n.startsWith('ifcsite') || GELAENDE_GANZ.includes(n) || n.split(/[\s_\-.,;:/\\()[\]]+/u).some((w) => GELAENDE_WOERTER.includes(w));
}

export function istGlasName(name: string): boolean {
  const n = name.toLowerCase().replace(KEIN_GLAS, ' ');
  return GLAS_WOERTER.some((w) => n.includes(w));
}

/** Sagt der Name etwas («Beton»), oder ist er eine Vorgabe des Programms («Material.001»)? */
export function istBenanntesMaterial(name: string): boolean {
  return !NAMENLOS.test(name.trim());
}

export interface BauteilMerkmale {
  kind?: unknown;
  predefined?: unknown;
  openingType?: unknown;
  gelaende?: boolean;
  /** Weitere Namen (Objekt, Elternteile) für die Namensregel. */
  namen?: readonly string[];
}

export function artUndHerkunft(name: string, m: BauteilMerkmale = {}): { art: ModellArt; herkunft: ArtHerkunft } {
  if (m.gelaende) return { art: 'gelaende', herkunft: 'gelaende' };
  const dach = DACH_TYPEN.includes(String(m.predefined ?? '').toUpperCase());
  const kind = typeof m.kind === 'string' ? m.kind.toLowerCase() : '';
  if (kind && Object.hasOwn(KIND_ZU_ART, kind)) {
    if (kind === 'slab' && dach) return { art: 'dach', herkunft: 'kind' };
    if (kind === 'opening' && ['tuer', 'door'].includes(String(m.openingType ?? '').toLowerCase())) return { art: 'uebrige', herkunft: 'kind' };
    return { art: KIND_ZU_ART[kind]!, herkunft: 'kind' };
  }
  const klasse = IFC_PRAEFIX.exec(name)?.[1];
  if (klasse && Object.hasOwn(IFC_ZU_ART, klasse)) {
    if ((klasse === 'IfcSlab' || klasse === 'IfcCovering') && dach) return { art: 'dach', herkunft: 'ifc' };
    return { art: IFC_ZU_ART[klasse]!, herkunft: 'ifc' };
  }
  if (kind) return { art: 'uebrige', herkunft: 'kind' };
  const texte = [name, ...(m.namen ?? [])].map((n) => n.toLowerCase());
  for (const [art, woerter] of NAME_ZU_ART) {
    for (const t of texte) {
      if (woerter.some((w) => t.includes(w))) return { art, herkunft: 'name' };
      if (art === 'fenster' && NAME_OEFFNUNG.some((w) => t.includes(w)) && !NAME_TUER.some((w) => t.includes(w))) return { art, herkunft: 'name' };
    }
  }
  return { art: 'uebrige', herkunft: 'unbestimmt' };
}

// ── Lesen ──────────────────────────────────────────────────────────────────

export interface ModellMaterial {
  name: string;
  /**
   * Bauteile, die das Material tragen. Nennt die Datei zu einem Knoten das Bauteil (`entityId`, KosmoOrbit),
   * zählen seine Teile zusammen einmal; sonst zählt jeder Knoten mit einem Netz, wie am Bildrechner.
   */
  bauteile: number;
  /** Davon Gelände: Dort gilt keine Wahl. */
  gelaende: number;
  /** Bauteile, die eine Wahl je Art annehmen, je Art gezählt. */
  jeArt: Partial<Record<ModellArt, number>>;
  /** Bauteile, die nur beim Namen zu belegen sind: Scheiben und benannte Materialien ohne Art. */
  fest: number;
  /** Trägt es in der Datei eine Farbe? Sonst ist es dort grau. */
  farbe: boolean;
}

interface GltfKnoten { name?: string; mesh?: number; children?: number[]; extras?: Record<string, unknown> }
interface GltfMaterial { name?: string; extras?: Record<string, unknown>; extensions?: Record<string, { transmissionFactor?: unknown }> }

interface GltfInhalt { nodes?: GltfKnoten[]; meshes?: { primitives?: { material?: number }[] }[]; materials?: GltfMaterial[] }

function liesGlb(glb: ArrayBuffer): GltfInhalt | null {
  try {
    const dv = new DataView(glb);
    if (dv.getUint32(0, true) !== 0x46546c67 || dv.getUint32(16, true) !== 0x4e4f534a) return null;
    return JSON.parse(new TextDecoder().decode(new Uint8Array(glb, 20, dv.getUint32(12, true)))) as GltfInhalt;
  } catch {
    return null;
  }
}

// ── Die IFC, wie der Umwandler der Visbox sie liest ────────────────────────
// Gelesen wird, was `exportIfc` (`ifc/export.ts`) schreibt, nicht jede fremde IFC. Drei Regeln stammen aus
// `ifc_to_glb_runner`: Ein Körper trägt den Namen seines Stils; ohne Stil trägt er alle Materialnamen
// des Bauteils («mein-lehm + daemmung-mw»), ohne Farbe; Fenster und Türen ohne Stil bleiben ohne Namen.
// Die Probe `kv-materialknoten-datei.test.tsx` in KosmoOrbit hält das Ergebnis gegen Umwandler und Blender.

const IFC_KLASSEN = [
  'IfcWall', 'IfcSlab', 'IfcRoof', 'IfcStair', 'IfcRailing', 'IfcColumn', 'IfcBeam', 'IfcWindow', 'IfcDoor',
  'IfcFurnishingElement', 'IfcBuildingElementProxy', 'IfcGeographicElement', 'IfcDiscreteAccessory',
];
/** So lang ist der Name eines Bauteils im Knotennamen höchstens (`NAME_HOECHSTENS` im Umwandler). */
const IFC_NAME_HOECHSTENS = 24;

/** Die Angaben eines Satzes, an den Kommas der obersten Ebene getrennt. */
function ifcAngaben(text: string): string[] {
  const aus: string[] = [];
  let tiefe = 0;
  let von = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "'") {
      const zu = text.indexOf("'", i + 1); // ein verdoppeltes Hochkomma öffnet gleich wieder
      if (zu < 0) break;
      i = zu;
    } else if (c === '(') tiefe++;
    else if (c === ')') tiefe--;
    else if (c === ',' && tiefe === 0) {
      aus.push(text.slice(von, i));
      von = i + 1;
    }
  }
  return [...aus, text.slice(von)];
}

/** Ein STEP-Text ohne Hochkommas und Umschreibungen (Gegenstück zu `str` in `ifc/export.ts`); `$` ist leer. */
const ifcText = (roh: string | undefined): string =>
  roh?.startsWith("'")
    ? roh.slice(1, -1).replace(/''|\\\\|\\X2\\([0-9A-F]*)\\X0\\/g, (t, hex?: string) =>
        hex === undefined ? t[0]! : hex.replace(/.{4}/g, (h) => String.fromCharCode(parseInt(h, 16))))
    : '';

const ifcVerweise = (roh: string | undefined): string[] => roh?.match(/#\d+/g) ?? [];

function liesIfc(ifc: string): GltfInhalt | null {
  if (!ifc.startsWith('ISO-10303-21')) return null;
  const saetze = new Map<string, { typ: string; roh: string }>();
  const kopf = /#(\d+)=([A-Z0-9_]+)\(/g;
  for (let k = kopf.exec(ifc); k; k = kopf.exec(ifc)) {
    // Das Ende ist der erste Strichpunkt ausserhalb eines Textes.
    let i = kopf.lastIndex;
    for (let ende = ifc.indexOf(';', i); ; ende = ifc.indexOf(';', i)) {
      if (ende < 0) return { nodes: [], meshes: [], materials: [] }; // abgebrochene Datei
      const auf = ifc.indexOf("'", i);
      if (auf < 0 || auf > ende) {
        saetze.set(`#${k[1]}`, { typ: k[2]!, roh: ifc.slice(kopf.lastIndex, ende - 1) });
        kopf.lastIndex = ende;
        break;
      }
      const zu = ifc.indexOf("'", auf + 1);
      i = zu < 0 ? ifc.length : zu + 1;
    }
  }
  const angaben = (id: string | undefined): string[] => ifcAngaben(saetze.get(id ?? '')?.roh ?? '');
  const typVon = (id: string | undefined): string => saetze.get(id ?? '')?.typ ?? '';
  const materials: GltfMaterial[] = [];
  const nummern = new Map<string, number>();
  const nummer = (m: GltfMaterial): number => {
    const key = JSON.stringify(m);
    if (!nummern.has(key)) nummern.set(key, materials.push(m) - 1);
    return nummern.get(key)!;
  };

  const stilAm = new Map<string, number>(); // Körper → Material
  const zugewiesen = new Map<string, string[]>(); // Bauteil → Materialnamen
  const namenHinter = (id: string): string[] => {
    if (typVon(id) === 'IFCMATERIAL') return [ifcText(angaben(id)[0])];
    const feld = typVon(id) === 'IFCMATERIALLAYERSETUSAGE' || typVon(id) === 'IFCMATERIALLAYERSET' || typVon(id) === 'IFCMATERIALLAYER' ? angaben(id)[0] : undefined;
    return ifcVerweise(feld).flatMap(namenHinter);
  };
  for (const [id, { typ }] of saetze) {
    if (typ === 'IFCSTYLEDITEM') {
      const [koerper, stile] = angaben(id);
      const [name, , teile] = angaben(ifcVerweise(stile)[0]);
      const durchsicht = Number(angaben(ifcVerweise(teile)[0])[1]);
      if (koerper && name) {
        stilAm.set(koerper, nummer({
          name: ifcText(name),
          ...(durchsicht > 0 ? { extensions: { KHR_materials_transmission: { transmissionFactor: durchsicht } } } : {}),
        }));
      }
    } else if (typ === 'IFCRELASSOCIATESMATERIAL') {
      const a = angaben(id);
      const namen = [...new Set(ifcVerweise(a[5]).flatMap(namenHinter))];
      for (const bauteil of ifcVerweise(a[4])) zugewiesen.set(bauteil, namen);
    }
  }

  const nodes: GltfKnoten[] = [];
  const meshes: { primitives: { material?: number }[] }[] = [];
  for (const [id, { typ }] of saetze) {
    // Nur Bauteile haben an siebter Stelle eine Darstellung (Räume und Aussparungen auch, aber ohne Material); die grossen Punktlisten bleiben ungelesen.
    if (!/^IFC(?!CARTESIAN|TRIANGULATED|POLY|FACE|REL|SHAPE)/.test(typ)) continue;
    const a = angaben(id);
    if (typVon(a[6]) !== 'IFCPRODUCTDEFINITIONSHAPE') continue;
    const klasse = IFC_KLASSEN.find((k) => k.toUpperCase() === typ) ?? `Ifc${typ[3]}${typ.slice(4).toLowerCase()}`;
    const oeffnung = klasse === 'IfcWindow' || klasse === 'IfcDoor';
    const namen = zugewiesen.get(id) ?? [];
    const ersatz = namen.length > 0 && !oeffnung ? nummer({ name: namen.join(' + '), extras: { ohne_farbe: true, zugewiesen: true } }) : undefined;
    const koerper = ifcVerweise(angaben(a[6])[2]).flatMap((d) => ifcVerweise(angaben(d)[3]));
    const name = ifcText(a[2]).trim().split(/\s+/).join('_').slice(0, IFC_NAME_HOECHSTENS);
    const vordefiniert = /^\.(\w+)\.$/.exec(a[8] ?? '')?.[1];
    nodes.push({
      name: `${klasse}_${name ? `${name}_` : ''}${ifcText(a[0])}`,
      mesh: meshes.length,
      extras: {
        ...(vordefiniert && !['NOTDEFINED', 'USERDEFINED'].includes(vordefiniert) ? { PredefinedType: vordefiniert } : {}),
        ...(klasse === 'IfcRoof' ? { kind: 'roof' } : {}),
        ...(oeffnung ? { kind: 'opening', openingType: klasse === 'IfcDoor' ? 'tuer' : 'fenster' } : {}),
      },
    });
    meshes.push({ primitives: koerper.map((k) => stilAm.get(k) ?? ersatz).map((m) => (m === undefined ? {} : { material: m })) });
  }
  return { nodes, meshes, materials };
}

/** Die Materialien einer glb oder einer IFC aus KosmoOrbit, das häufigste zuerst, bei Gleichstand nach dem Namen. Unlesbar: `null`. */
export function modellMaterialien(datei: ArrayBuffer | string): ModellMaterial[] | null {
  const js = typeof datei === 'string' ? liesIfc(datei) : liesGlb(datei);
  if (!js) return null;
  const knoten = js.nodes ?? [];
  const stoffe = js.materials ?? [];
  const eltern = new Map<number, number>();
  knoten.forEach((k, i) => (k.children ?? []).forEach((c) => eltern.set(c, i)));
  const aus = new Map<string, ModellMaterial>();
  const gezaehlt = new Set<string>();
  knoten.forEach((k, i) => {
    if (k.mesh === undefined) return;
    const kette: GltfKnoten[] = [];
    for (let j: number | undefined = i; j !== undefined && kette.length <= knoten.length; j = eltern.get(j)) kette.push(knoten[j]!);
    const merkmal = (...namen: string[]): unknown => {
      for (const e of kette) for (const n of namen) if (e.extras?.[n] !== undefined && e.extras[n] !== null && e.extras[n] !== '') return e.extras[n];
      return undefined;
    };
    const nummern = new Set((js.meshes?.[k.mesh]?.primitives ?? []).map((p) => p.material).filter((m): m is number => m !== undefined));
    const eigene = [...nummern].map((m) => stoffe[m]).filter((m): m is GltfMaterial => m !== undefined);
    const objekt = k.name ?? '';
    const name = kette.find((e) => IFC_PRAEFIX.test(e.name ?? ''))?.name ?? objekt;
    const gelaende = [objekt, name, ...eigene.filter((m) => !m.extras?.['zugewiesen']).map((m) => m.name ?? '')].some(istGelaendeName);
    const { art, herkunft } = artUndHerkunft(name, {
      kind: merkmal('kind'),
      predefined: merkmal('PredefinedType', 'predefined_type'),
      openingType: merkmal('openingType', 'opening_type'),
      gelaende,
      namen: kette.map((e) => e.name ?? ''),
    });
    // Eine Tür aus Rahmen und Blatt sind in der glb aus KosmoOrbit mehrere Knoten, «<Kennung>:<Teil>».
    const kennung = k.extras?.['entityId'];
    const bauteil = typeof kennung === 'string' && kennung ? `e ${kennung.split(':')[0]}` : `k ${i}`;
    for (const m of eigene) {
      if (!m.name || gezaehlt.has(`${bauteil}|${m.name}`)) continue;
      gezaehlt.add(`${bauteil}|${m.name}`);
      const z = aus.get(m.name) ?? { name: m.name, bauteile: 0, gelaende: 0, jeArt: {}, fest: 0, farbe: false };
      aus.set(m.name, z);
      const ohneFarbe = !!m.extras?.['ohne_farbe'];
      const durchlass = m.extensions?.['KHR_materials_transmission']?.transmissionFactor;
      const glas = istGlasName(m.name) || (typeof durchlass === 'number' && durchlass > 0);
      z.bauteile++;
      z.farbe ||= !ohneFarbe;
      if (art === 'gelaende') z.gelaende++;
      else if ((art === 'fenster' && glas) || (herkunft === 'unbestimmt' && istBenanntesMaterial(m.name) && !ohneFarbe)) z.fest++;
      else z.jeArt[art] = (z.jeArt[art] ?? 0) + 1;
    }
  });
  // Nach Zeichenwert wie in Python, nicht nach Landessprache: Beide Listen stehen gleich da.
  return [...aus.values()].sort((a, b) => b.bauteile - a.bauteile || (a.name < b.name ? -1 : 1));
}

// ── Die Wahl am Knoten ─────────────────────────────────────────────────────

/** Der Parameter am Knoten «Oberfläche»: ein Text mit `{Materialname: {id, massstab?, drehung?}}`. */
export const JE_MATERIAL_PARAM = 'jeMaterial';
/** Längere Namen nimmt der Vertrag nicht (`render.materialien.je_material`). */
export const MATERIALNAME_HOECHSTENS = 1000;

export interface JeMaterialWahl { id: string; massstab?: number; drehung?: number }

/** Die Wahl je Name. Was nicht zu lesen ist, fällt weg; ein Knoten von früher hat keine. */
export function liesJeMaterial(params: Record<string, unknown> | undefined): Map<string, JeMaterialWahl> {
  const roh = params?.[JE_MATERIAL_PARAM];
  const aus = new Map<string, JeMaterialWahl>();
  if (typeof roh !== 'string' || !roh) return aus;
  let js: unknown;
  try {
    js = JSON.parse(roh);
  } catch {
    return aus;
  }
  if (typeof js !== 'object' || js === null || Array.isArray(js)) return aus;
  for (const [name, w] of Object.entries(js)) {
    const wahl = w as JeMaterialWahl | null;
    if (!name.trim() || name.length > MATERIALNAME_HOECHSTENS || typeof wahl !== 'object' || typeof wahl?.id !== 'string') continue;
    aus.set(name, {
      id: wahl.id,
      ...(typeof wahl.massstab === 'number' ? { massstab: wahl.massstab } : {}),
      ...(typeof wahl.drehung === 'number' ? { drehung: wahl.drehung } : {}),
    });
  }
  return aus;
}

/** Zurück in den Parameter, nach Namen geordnet: Dieselbe Wahl ist derselbe Text. */
export function schreibeJeMaterial(wahl: ReadonlyMap<string, JeMaterialWahl>): string {
  if (wahl.size === 0) return '';
  return JSON.stringify(Object.fromEntries([...wahl].sort(([a], [b]) => (a < b ? -1 : 1))));
}

export type WasGilt =
  | { stand: 'fehlt' }
  | { stand: 'gelaende' }
  | { stand: 'eigen'; id: string }
  | { stand: 'art'; arten: ModellArt[]; rest: number }
  | { stand: 'datei'; farbe: boolean };

/** Was für ein Material gilt: eigene Wahl, Bauteil-Art oder die Datei. `m` fehlt: nicht im Modell. */
export function wasGilt(m: ModellMaterial | undefined, eigen: JeMaterialWahl | undefined, gewaehlteArten: ReadonlySet<string>): WasGilt {
  if (!m) return { stand: 'fehlt' };
  if (m.gelaende === m.bauteile) return { stand: 'gelaende' };
  if (eigen) return { stand: 'eigen', id: eigen.id };
  const arten = (Object.keys(m.jeArt) as ModellArt[]).filter((a) => gewaehlteArten.has(a));
  if (arten.length === 0) return { stand: 'datei', farbe: m.farbe };
  return { stand: 'art', arten, rest: m.bauteile - m.gelaende - arten.reduce((s, a) => s + m.jeArt[a]!, 0) };
}
