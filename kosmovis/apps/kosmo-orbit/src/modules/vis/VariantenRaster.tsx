import { useState, type KeyboardEvent as ReactKeyboardEvent, type SyntheticEvent } from 'react';
import { createPortal } from 'react-dom';
import { VIS_STIMMUNGEN } from '@kosmo/kernel';
import { KDialog, KTabs, KTooltip } from '@kosmo/ui';
import { BildAblageZeile } from './BildAblageZeile';
import { BridgeBild } from './BridgeBild';
import { FreiesBildMarke } from './FreiesBildMarke';
import { useVisRuntime } from './vis-runtime';
import { StandMarke, standWort } from './VariantenDaumen';
import { useBildStand, useVariantenBestellung, variantenZellen, exportZusatzDerZelle, zellenTitel, type VariantenZelle } from './varianten';
import type { QaUrteil } from './varianten-diff';

/**
 * Das RASTER im Bildvergleich (Owner-Entscheid 92, Blatt 23; L24 Bildweg Varianten, E246):
 * Zeilen Standpunkte, Spalten Stimmungen, je Entwurf ein Reiter. Jede Zelle traegt ihr Bild und
 * das Pruefurteil als Punkt; ein Klick zeigt sie gross. Eine leere Zelle sagt mit einem Satz, was
 * los ist: «wartet auf Freigabe», «rechnet», «fehlgeschlagen — …».
 *
 * Steht im Koerper des Bildvergleichs (feste Hoehe, `KOERPER_H.vergleich`): die Zellen teilen
 * sich die Hoehe, das Bild passt sich ein. Hat der Varianten-Knoten noch nichts bestellt, sagt
 * das Raster genau das.
 */
const PUNKT_KLASSE: Record<QaUrteil, string> = {
  bestanden: 'vis-raster-punkt--ok',
  durchgefallen: 'vis-raster-punkt--fehl',
  'nicht-beurteilbar': 'vis-raster-punkt--neutral',
  'ohne-qa': 'vis-raster-punkt--leer',
  'bild-geaendert': 'vis-raster-punkt--neutral',
};
const URTEIL_TEXT: Record<QaUrteil, string> = {
  bestanden: 'Prüfung bestanden',
  durchgefallen: 'Prüfung durchgefallen',
  'nicht-beurteilbar': 'nicht beurteilbar',
  'ohne-qa': 'ohne Prüfurteil',
  'bild-geaendert': 'Bild geändert, Urteil gilt nicht',
};

export function VariantenRaster({ variantenId }: { variantenId: string }) {
  const bestellung = useVariantenBestellung((s) => s.bestellungen[variantenId]);
  const laeufe = useVisRuntime((s) => s.laeufe);
  useBildStand();
  const [reiter, setReiter] = useState<string | null>(null);
  const [gross, setGross] = useState<VariantenZelle | null>(null);

  if (!bestellung) {
    return (
      <div className="vis-raster-leer" data-testid="varianten-raster-leer">
        Noch keine Varianten bestellt — am Knoten «Varianten» bestellen.
      </div>
    );
  }
  const zellen = variantenZellen(bestellung, laeufe);
  const entwurf = reiter && bestellung.entwuerfe.some((e) => e.id === reiter) ? reiter : bestellung.entwuerfe[0]?.id ?? '';
  const zelle = (standpunkt: string, stimmung: string) =>
    zellen.find((z) => z.standpunkt === standpunkt && z.stimmung === stimmung && z.entwurf === entwurf);
  const spalten = bestellung.stimmungen.length;
  // Generalprobe 373 (S12): ein freies Bild (Visbox-Entscheid 149) traegt seine Marke auch im Bildvergleich — einmal
  // ueber dem Raster (die Zellen sind dafuer zu schmal) und ganz in der grossen Ansicht. Vorher fehlte sie hier.
  const freies = zellen.some((z) => z.zustand === 'fertig' && z.freiesBild === true);
  // Die grosse Ansicht hält ihre Zelle fest; ihr Stand ist der von jetzt.
  const grossJetzt = gross ? zellen.find((z) => z.jobId === gross.jobId && z.bild === gross.bild) : undefined;
  const mehrereEntwuerfe = bestellung.entwuerfe.length > 1;

  return (
    <div className="vis-raster" data-testid="varianten-raster" onPointerDown={(e) => e.stopPropagation()}>
      {(mehrereEntwuerfe || freies) && (
        <div className="vis-raster-oben">
          {mehrereEntwuerfe && (
            <KTabs
              size="sm"
              items={bestellung.entwuerfe.map((e) => ({ id: e.id, label: e.name, testid: `varianten-raster-reiter-${e.id}` }))}
              aktiv={entwurf}
              onChange={setReiter}
              data-testid="varianten-raster-reiter"
            />
          )}
          {freies && <FreiesBildMarke lauf={{ freiesBild: true }} testid="varianten-raster-freies-bild" form="abzeichen" />}
        </div>
      )}
      <div
        className="vis-raster-gitter"
        style={{ gridTemplateColumns: `minmax(0, 0.8fr) repeat(${spalten}, minmax(0, 1fr))`, gridTemplateRows: `auto repeat(${bestellung.zeilen.length}, minmax(0, 1fr))` }}
      >
        <span />
        {bestellung.stimmungen.map((m) => (
          <span key={m} className="vis-raster-kopf">
            {VIS_STIMMUNGEN[m]?.label ?? m}
          </span>
        ))}
        {bestellung.zeilen.map((standpunkt) => (
          <Zeile key={standpunkt} standpunkt={standpunkt} stimmungen={bestellung.stimmungen} zelle={zelle} onGross={setGross} />
        ))}
      </div>
      {/* Blatt 36 (Nachgang): per Portal an `document.body` wie die grosse Ansicht des Verlaufs — in der
          gezoomten Knotenebene lag der Dialog sonst nach der Ebene statt nach dem Fenster. */}
      {gross &&
        gross.jobId &&
        gross.bild &&
        typeof document !== 'undefined' &&
        createPortal(
          <div onKeyDown={(e) => halteTaste(e, () => setGross(null))} onPointerDown={halte} onClick={halte} onDoubleClick={halte} onWheel={halte}>
            <KDialog
              titel={`${gross.standpunkt} · ${VIS_STIMMUNGEN[gross.stimmung]?.label ?? gross.stimmung} · ${bestellung.entwuerfe.find((e) => e.id === gross.entwurf)?.name ?? gross.entwurf}`}
              onClose={() => setGross(null)}
              breite={900}
              data-testid="varianten-raster-gross"
            >
              {/* S12: die Marke VOR dem Bild — unter einem hohen Bild lag sie sonst hinter der Fusszeile. */}
              <StandMarke zelle={grossJetzt ?? gross} testid="varianten-raster-gross-stand" form="zeile" />
              <FreiesBildMarke lauf={gross} testid="varianten-raster-gross-freies-bild" form="zeile" />
              <BridgeBild jobId={gross.jobId} imageName={gross.bild} alt={`${gross.standpunkt}${standWort(grossJetzt ?? gross)}`} className="vis-img-full" />
              {gross.urteil && <p className="vis-raster-gross-urteil">{URTEIL_TEXT[gross.urteil]}</p>}
              {/* Visbox-Gegenprobe 328 (S9): C121 verspricht «Exportieren» in der grossen Ansicht JEDES Laufs — die
                  Varianten hatten keines. Dieselbe Fusszeile wie im Verlauf des Render-Knotens. */}
              <BildAblageZeile
                fuss
                testid="varianten-raster-gross"
                titel={zellenTitel(gross, bestellung)}
                lauf={{
                  jobId: gross.jobId,
                  bild: gross.bild,
                  guete: gross.guete,
                  exportZusatz: exportZusatzDerZelle(gross, bestellung),
                  ...(gross.lizenz ?? {}),
                }}
              />
            </KDialog>
          </div>,
          document.body,
        )}
    </div>
  );
}

/** Ereignisse aus der grossen Ansicht gehoeren ihr (nicht dem Knoten, nicht der Leinwand). */
function halte(e: SyntheticEvent): void {
  e.stopPropagation();
}
/** Escape schliesst hier selbst: der Riegel oben haelt das Ereignis auch vom Horcher des Dialogs fern. */
function halteTaste(e: ReactKeyboardEvent, schliessen: () => void): void {
  e.stopPropagation();
  if (e.key === 'Escape') {
    e.preventDefault();
    schliessen();
  }
}

function Zeile({
  standpunkt,
  stimmungen,
  zelle,
  onGross,
}: {
  standpunkt: string;
  stimmungen: readonly string[];
  zelle: (standpunkt: string, stimmung: string) => VariantenZelle | undefined;
  onGross: (z: VariantenZelle) => void;
}) {
  return (
    <>
      <KTooltip text={standpunkt} lage="unten">
        <span tabIndex={0} className="vis-raster-zeilenkopf">
          {standpunkt}
        </span>
      </KTooltip>
      {stimmungen.map((m) => {
        const z = zelle(standpunkt, m);
        const testid = `varianten-zelle-${standpunkt}-${m}`;
        if (!z) return <span key={m} className="vis-raster-zelle" data-testid={testid} />;
        if (z.zustand === 'fertig' && z.jobId && z.bild) {
          return (
            <KTooltip key={m} text={`${standpunkt} · ${VIS_STIMMUNGEN[m]?.label ?? m}: ${z.urteil ? URTEIL_TEXT[z.urteil] : 'fertig'}${standWort(z)} — Klick vergrössert`} lage="unten">
              <button type="button" className="vis-raster-zelle vis-raster-zelle--bild" data-testid={testid} data-zustand="fertig" onClick={() => onGross(z)}>
                <BridgeBild jobId={z.jobId} imageName={z.bild} alt={`${standpunkt}, ${m}${standWort(z)}`} className="vis-raster-bild" />
                <StandMarke zelle={z} testid={`${testid}-stand`} form="streifen" />
                {z.urteil && <span className={`vis-raster-punkt ${PUNKT_KLASSE[z.urteil]}`} data-testid={`${testid}-urteil`} data-urteil={z.urteil} />}
              </button>
            </KTooltip>
          );
        }
        return (
          <KTooltip key={m} text={z.satz} lage="unten">
            <span
              tabIndex={0}
              className={`vis-raster-zelle vis-raster-zelle--leer${z.zustand === 'fehlgeschlagen' || z.zustand === 'nicht-gesendet' ? ' vis-raster-zelle--fehl' : ''}`}
              data-testid={testid}
              data-zustand={z.zustand}
            >
              {z.zustand === 'wartet' ? 'wartet' : z.zustand === 'rechnet' ? 'rechnet' : z.zustand === 'nicht-gesendet' ? 'nicht gesendet' : 'fehlgeschlagen'}
            </span>
          </KTooltip>
        );
      })}
    </>
  );
}
