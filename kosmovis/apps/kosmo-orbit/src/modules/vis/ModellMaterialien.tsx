import { useMemo, useRef, useState, useSyncExternalStore, type SyntheticEvent } from 'react';
import { createPortal } from 'react-dom';
import {
  evaluiereGraph,
  exportGlb,
  exportIfc,
  JE_MATERIAL_PARAM,
  liesJeMaterial,
  MATERIAL_VORGABEN,
  MATERIALNAME_HOECHSTENS,
  modellMaterialien,
  schreibeJeMaterial,
  VIS_BAUTEIL_ARTEN,
  VIS_MATERIAL_BIBLIOTHEK,
  vorgeschaltet,
  wasGilt,
  type JeMaterialWahl,
  type KosmoDoc,
  type ModellMaterial,
  type VisGraph,
  type VisNode,
  type WasGilt,
} from '@kosmo/kernel';
import { KButton, KCheckbox, KDialog, KInput, KNumberField, KSelect, meldeFehler } from '@kosmo/ui';
import { ohneVerlauf, useProject } from '../../state/project-store';
import { mitZahl } from './einzahl';
import { abonniereModellLaden, modellLadenWirt, modellLadeStand } from './modell-laden';
import { grundlagenNachfuehren, modellGehtAlsIfc } from './vis-jobs';
import './modell-materialien.css';

/*
 * A1425 (22.12.2026): die Materialien des Modells beim Namen, am Knoten «Oberfläche».
 *
 * Am Knoten steht nur ein Knopf mit dem Stand («2 von 82 belegt»). Die Liste liegt in einem
 * Fenster: 82 Namen haben im Knoten keinen Platz, und eine Insel bekommt kein rollbares Menü (E-10).
 * Kopf mit Suche und Fuss mit den Knöpfen bleiben stehen, nur die Liste dazwischen rollt.
 *
 * Jede Änderung ist EIN Befehl am Dokument, also ein Schritt zurück, auch für zwanzig Namen.
 */

export const MODELL_MATERIALIEN_KNOPF_H = 24;

const STOFF = new Map(VIS_MATERIAL_BIBLIOTHEK.map((m) => [m.id, m.label]));
const ART = new Map<string, string>(VIS_BAUTEIL_ARTEN.map((a) => [a.art, a.label]));
const stoffName = (id: string): string => STOFF.get(id) ?? `«${id}» (nicht in der Bibliothek)`;

function lies(doc: KosmoDoc, alsIfc: boolean): ModellMaterial[] | null {
  try {
    return modellMaterialien(alsIfc ? exportIfc(doc) : exportGlb(doc, doc.settings.projectName));
  } catch {
    return null; // noch kein Modell
  }
}

/**
 * In welcher Datei das Modell mit diesem Knoten hinausgeht, je Render-Knoten dahinter; ohne einen gilt,
 * was eine Bestellung ohne Kamera-Knoten täte. In der IFC (KosmoOrbit, Entwurf mit Räumen) ist eine Tür
 * eine Tür, in der glb eine Öffnung: Das Fenster muss dieselbe Datei lesen wie der Bildrechner. Eine
 * Skizze zählt hier nicht: Es gibt sie nur in der Visbox, und dort geht immer die glb.
 */
function dateien(doc: KosmoDoc, graph: VisGraph, nodeId: string): { alsIfc: boolean; beide: boolean } {
  if (!modellGehtAlsIfc(doc, {})) return { alsIfc: false, beide: false };
  const wege = [...evaluiereGraph(doc, graph).renderAuftraege]
    .filter(([render]) => vorgeschaltet(graph, render, 'material').some((n) => n.id === nodeId))
    .map(([, { skizze: _skizze, ...a }]) => modellGehtAlsIfc(doc, a));
  return { alsIfc: wege.length === 0 || wege.includes(true), beide: wege.includes(true) && wege.includes(false) };
}

/**
 * Die Materialien des geladenen Modells. In der Visbox liegt die glb schon da: gelesen wird bei
 * jedem Laden, damit der Knoten gleich sagt, was fehlt. In KosmoOrbit müsste die Datei erst aus dem
 * Entwurf entstehen; dort wird nur gelesen, solange das Fenster offen ist.
 */
function useModellMaterialien(offen: boolean, graph: VisGraph, nodeId: string): { liste: ModellMaterial[] | null; beide: boolean } {
  const doc = useProject((s) => s.doc);
  const zustand = useSyncExternalStore(abonniereModellLaden, () => modellLadeStand().zustand);
  const lesen = offen || (modellLadenWirt() !== null && zustand.stand !== 'laeuft');
  const { alsIfc, beide } = lesen ? dateien(doc, graph, nodeId) : { alsIfc: false, beide: false };
  const liste = useMemo(() => (lesen ? lies(doc, alsIfc) : null), [doc, zustand, lesen, alsIfc]); // eslint-disable-line react-hooks/exhaustive-deps
  return { liste, beide };
}

/** Was am Knoten «Material» je Art hängt: Art → Stoff. */
function gewaehlteArten(graph: VisGraph, nodeId: string): Map<string, string> {
  const aus = new Map<string, string>();
  for (const { art } of VIS_BAUTEIL_ARTEN) {
    const kante = graph.edges.find((e) => e.to === nodeId && e.toPort === art);
    const m = kante ? graph.nodes.find((n) => n.id === kante.from) : undefined;
    const id = m?.typ === 'materialTextur' ? m.params?.['bibliothek'] : undefined;
    if (typeof id === 'string' && STOFF.has(id)) aus.set(art, id);
  }
  return aus;
}

/** Die Spalte «Was gilt» für einen Menschen. */
export function giltSatz(g: WasGilt, arten: ReadonlyMap<string, string>, eigen?: JeMaterialWahl): string {
  switch (g.stand) {
    case 'fehlt':
      return eigen ? `Fehlt im Modell, belegt mit ${stoffName(eigen.id)}` : 'Fehlt im Modell';
    case 'gelaende':
      return eigen ? `Nur noch am Gelände, die Wahl ${stoffName(eigen.id)} gilt dort nicht` : 'Gelände: bleibt, wie es ist';
    case 'eigen':
      return `Eigene Wahl: ${stoffName(g.id)}`;
    case 'art': {
      const teile = g.arten.map((a) => `${ART.get(a) ?? a}: ${stoffName(arten.get(a) ?? '')}`).join(', ');
      return g.rest > 0 ? `${teile}; ${mitZahl(g.rest, 'Bauteil', 'Bauteile')} aus der Datei` : teile;
    }
    default:
      return g.farbe ? 'Farbe aus der Datei' : 'Aus der Datei, dort ohne Farbe';
  }
}

export function materialienStand(liste: readonly ModellMaterial[] | null, wahl: ReadonlyMap<string, JeMaterialWahl>): { text: string; fehlt: number } {
  if (!liste) return { text: wahl.size > 0 ? `${wahl.size} belegt, Liste …` : 'Materialien wählen …', fehlt: 0 };
  const namen = new Map(liste.map((m) => [m.name, m]));
  const fehlt = [...wahl.keys()].filter((n) => !namen.has(n)).length;
  // Am Gelände gilt keine Wahl: Was nur noch dort liegt, ist nicht belegt.
  const amGelaende = [...wahl.keys()].filter((n) => wasGilt(namen.get(n), undefined, new Set()).stand === 'gelaende').length;
  const kopf = wahl.size > 0 ? `${wahl.size - fehlt - amGelaende} von ${liste.length} belegt` : mitZahl(liste.length, 'Material', 'Materialien');
  return { text: `${[kopf, ...(fehlt > 0 ? [mitZahl(fehlt, 'fehlt', 'fehlen')] : []), ...(amGelaende > 0 ? [`${amGelaende} nur am Gelände`] : [])].join(', ')} …`, fehlt };
}

export function ModellMaterialienKnopf({ graph, node }: { graph: VisGraph; node: VisNode }) {
  const [offen, setOffen] = useState(false);
  const { liste, beide } = useModellMaterialien(offen, graph, node.id);
  const wahl = liesJeMaterial(node.params);
  const stand = materialienStand(liste, wahl);
  // Ein Portal reicht Ereignisse im React-Baum weiter; am Knoten wären sie Ziehen und Löschen.
  const halt = (e: SyntheticEvent) => e.stopPropagation();
  return (
    <>
      <button
        type="button"
        className="vis-mm-knopf"
        data-testid="modell-materialien-knopf"
        data-fehlt={stand.fehlt || undefined}
        style={{ height: MODELL_MATERIALIEN_KNOPF_H }}
        onPointerDown={halt}
        onClick={() => setOffen(true)}
      >
        {stand.text}
      </button>
      {offen
        ? createPortal(
            <div onPointerDown={halt} onPointerUp={halt} onPointerMove={halt} onClick={halt} onDoubleClick={halt} onWheel={halt} onKeyDown={halt} onContextMenu={halt}>
              <MaterialienFenster graph={graph} node={node} liste={liste} beide={beide} wahl={wahl} onClose={() => setOffen(false)} />
            </div>,
            document.body,
          )
        : null}
    </>
  );
}

interface Zeile { name: string; m?: ModellMaterial; gilt: WasGilt; eigen?: JeMaterialWahl }

function MaterialienFenster({ graph, node, liste, beide, wahl, onClose }: { graph: VisGraph; node: VisNode; liste: ModellMaterial[] | null; beide: boolean; wahl: Map<string, JeMaterialWahl>; onClose: () => void }) {
  const [suche, setSuche] = useState('');
  const [markiert, setMarkiert] = useState<ReadonlySet<string>>(new Set());
  const [stoff, setStoff] = useState(VIS_MATERIAL_BIBLIOTHEK[0]!.id);
  const [massstab, setMassstab] = useState<number>(MATERIAL_VORGABEN.massstab_m);
  const [drehung, setDrehung] = useState<number>(MATERIAL_VORGABEN.drehungGrad);
  /**
   * Die Schritte, die dieses Fenster gemacht hat, wie sie im Verlauf liegen: Nur sie nimmt sein
   * «Rückgängig» zurück. Eine Zahl genügt nicht, denn Strg+Z nimmt sie am Fenster vorbei zurück.
   */
  const eigene = useRef(new Set<unknown>()).current;
  const letzter = () => useProject.getState().history.naechsterUndo();

  const arten = gewaehlteArten(graph, node.id);
  const artNamen = new Set(arten.keys());
  const bekannt = new Set((liste ?? []).map((m) => m.name));
  const zeile = (name: string, m?: ModellMaterial): Zeile => {
    const eigen = wahl.get(name);
    return { name, gilt: wasGilt(m, eigen, artNamen), ...(m ? { m } : {}), ...(eigen ? { eigen } : {}) };
  };
  // Was fehlt, steht zuoberst: Es ist das Einzige, was nach einem neuen Modell zu tun ist.
  const alle = [...(liste ? [...wahl.keys()].filter((n) => !bekannt.has(n)).map((n) => zeile(n)) : []), ...(liste ?? []).map((m) => zeile(m.name, m))];
  const worte = suche.toLocaleLowerCase('de').split(/\s+/).filter(Boolean);
  const gezeigt = alle.filter((z) => worte.every((w) => z.name.toLocaleLowerCase('de').includes(w)));
  const waehlbar = (z: Zeile) => z.eigen !== undefined || (z.m !== undefined && z.gilt.stand !== 'gelaende' && z.name.trim() !== '' && z.name.length <= MATERIALNAME_HOECHSTENS);
  const offenGezeigt = gezeigt.filter(waehlbar);
  const markiertGezeigt = offenGezeigt.filter((z) => markiert.has(z.name)).length;
  const verdeckt = markiert.size - markiertGezeigt;

  const markiere = (namen: readonly string[], an: boolean) => {
    const neu = new Set(markiert);
    for (const n of namen) if (an) neu.add(n); else neu.delete(n);
    setMarkiert(neu);
  };
  // Die Grundlage zum neuen Stand gehört zur Handlung. Als eigener Schritt im Verlauf nähme
  // «Rückgängig» nur sie zurück, und die Textur bliebe.
  const fuehreNach = () => ohneVerlauf(() => grundlagenNachfuehren(graph.id));
  const setze = (neu: Map<string, JeMaterialWahl>) => {
    const vorher = letzter();
    try {
      useProject.getState().runCommand('vis.nodeParametrieren', { graphId: graph.id, nodeId: node.id, params: { [JE_MATERIAL_PARAM]: schreibeJeMaterial(neu) } });
      if (letzter() !== vorher) eigene.add(letzter());
      setMarkiert(new Set());
      fuehreNach();
    } catch (err) {
      meldeFehler(err);
    }
  };
  const belege = () => {
    const w: JeMaterialWahl = {
      id: stoff,
      ...(massstab !== MATERIAL_VORGABEN.massstab_m ? { massstab } : {}),
      ...(drehung !== MATERIAL_VORGABEN.drehungGrad ? { drehung } : {}),
    };
    const neu = new Map(wahl);
    for (const z of alle) if (markiert.has(z.name) && z.m && z.gilt.stand !== 'gelaende') neu.set(z.name, w);
    setze(neu);
  };
  const hebeAuf = () => setze(new Map([...wahl].filter(([n]) => !markiert.has(n))));
  const zurueck = () => {
    if (eigene.has(letzter()) && useProject.getState().undo()) fuehreNach();
  };
  const markierteZeilen = alle.filter((z) => markiert.has(z.name));
  const fehlt = alle.length - (liste?.length ?? 0);

  return (
    <KDialog
      titel="Materialien des Modells"
      onClose={onClose}
      breite={960}
      data-testid="modell-materialien"
      fusszeile={
        <div className="vis-mm-fuss">
          <span className="vis-mm-markiert" data-testid="mm-markiert" role="status">
            {`${markiert.size} markiert`}
            {verdeckt > 0 ? `, ${verdeckt} nicht in der Suche` : ''}
          </span>
          <KSelect size="sm" value={stoff} onChange={(e) => setStoff(e.target.value)} aria-label="Textur" data-testid="mm-stoff">
            {VIS_MATERIAL_BIBLIOTHEK.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </KSelect>
          <label className="vis-mm-zahl">
            Massstab
            <KNumberField size="sm" value={massstab} min={0.05} max={20} step={0.1} onCommit={(v) => setMassstab(v)} suffix="m" aria-label="Massstab" />
          </label>
          <label className="vis-mm-zahl">
            Drehung
            <KNumberField size="sm" value={drehung} min={0} max={360} step={15} onCommit={(v) => setDrehung(v)} suffix="°" aria-label="Drehung" />
          </label>
          <KButton size="sm" tone="accent" disabled={!markierteZeilen.some((z) => z.m && z.gilt.stand !== 'gelaende')} onClick={belege} data-testid="mm-belegen">
            Textur geben
          </KButton>
          <KButton size="sm" disabled={!markierteZeilen.some((z) => z.eigen)} onClick={hebeAuf} data-testid="mm-aufheben">
            Wahl aufheben
          </KButton>
          <KButton size="sm" disabled={!eigene.has(letzter())} onClick={zurueck} data-testid="mm-zurueck">
            Rückgängig
          </KButton>
        </div>
      }
    >
      {!liste ? (
        <p data-testid="mm-leer">Noch kein Modell geladen. Die Liste steht hier, sobald am Knoten «Modell» eines geladen ist.</p>
      ) : alle.length === 0 ? (
        <p data-testid="mm-leer">Das Modell trägt keine Materialnamen. Texturen gibt es hier nur je Bauteil-Art, über die Eingänge des Knotens.</p>
      ) : (
        <>
          <div className="vis-mm-kopf">
            <KCheckbox
              size="sm"
              label="Alle"
              checked={offenGezeigt.length > 0 && markiertGezeigt === offenGezeigt.length}
              unbestimmt={markiertGezeigt > 0 && markiertGezeigt < offenGezeigt.length}
              disabled={offenGezeigt.length === 0}
              onChange={(e) => markiere(offenGezeigt.map((z) => z.name), e.target.checked)}
              data-testid="mm-alle"
            />
            <KInput size="sm" type="search" value={suche} onChange={(e) => setSuche(e.target.value)} placeholder="Suchen, zum Beispiel Beton" aria-label="Materialien suchen" data-testid="mm-suche" />
            <span data-testid="mm-zahl">{worte.length > 0 ? `${gezeigt.length} von ${alle.length}` : `${mitZahl(alle.length - fehlt, 'Material', 'Materialien')}${fehlt > 0 ? `, ${mitZahl(fehlt, 'fehlt', 'fehlen')}` : ''}`}</span>
          </div>
          {beide ? (
            <p data-testid="mm-zwei-dateien">Hinter diesem Knoten liegt auch ein Render-Knoten mit automatischer Kamera. Er bekommt das Modell ohne Räume, dort zählen Türen als Fenster. Die Liste gilt für die anderen.</p>
          ) : null}
          {gezeigt.length === 0 ? <p data-testid="mm-nichts">Kein Material mit diesem Namen.</p> : null}
          <ul className="vis-mm-liste" data-testid="mm-liste">
            {gezeigt.map((z) => (
              <li key={z.name} data-testid="mm-zeile" data-stand={z.gilt.stand}>
                <KCheckbox size="sm" label={z.name.trim() || '(nur Leerzeichen)'} checked={markiert.has(z.name)} disabled={!waehlbar(z)} onChange={(e) => markiere([z.name], e.target.checked)} />
                <span className="vis-mm-bauteile">{z.m ? mitZahl(z.m.bauteile, 'Bauteil', 'Bauteile') : ''}</span>
                <span className="vis-mm-gilt">{giltSatz(z.gilt, arten, z.eigen)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </KDialog>
  );
}
