import { KTooltip } from '@kosmo/ui';
import { BILD_GEAENDERT_SATZ, STAND_UNBEKANNT_SATZ } from './bild-urteil';
import type { NodeLauf } from './vis-runtime';
import './vis-visual.css';

/** A1521: «Bild geändert» oder «Stand unbekannt» am Bild eines Laufs, der ganze Satz in der Kurzhilfe. */
export function BildStandMarke({ lauf, bild, testid }: { lauf: Pick<NodeLauf, 'bildStaende'> | object; bild: string; testid: string }) {
  const stand = (lauf as Pick<NodeLauf, 'bildStaende'>).bildStaende?.[bild];
  if (!stand) return null;
  return (
    <KTooltip text={stand === 'geaendert' ? BILD_GEAENDERT_SATZ : STAND_UNBEKANNT_SATZ} lage="unten" className="vis-letzter-versuch-huelle">
      <span tabIndex={0} className="vis-guete-marke" data-testid={testid} data-stand={stand}>
        {stand === 'geaendert' ? 'Bild geändert' : 'Stand unbekannt'}
      </span>
    </KTooltip>
  );
}
