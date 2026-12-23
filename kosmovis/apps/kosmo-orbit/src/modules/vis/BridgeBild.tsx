import { KWarteOrt } from '@kosmo/ui';
import { useGeholtesBild } from './bild-stand';

/**
 * Bridge-Artefakt als Bild (HS3-Nachbesserung/Fable-Auflage 1). Ein direktes
 * `<img src="http://localhost:8600/…">` wird von der CSP `img-src` geblockt
 * (seit Serie I/B2) UND kann keinen Token-Header tragen — es zeigte still ein
 * kaputtes 16×16-Kästchen, während `toBeVisible()` grün blieb. Darum: das
 * Artefakt per `bridgeFetch` (Token + connect-src) als Blob holen und als
 * `blob:`-URL rendern (img-src erlaubt `blob:`). Fehlt/scheitert das Bild,
 * steht ein ehrlicher Hinweis statt eines toten Rahmens.
 */
export function BridgeBild({
  jobId,
  imageName,
  alt,
  testid,
  style,
  className,
}: {
  jobId: string;
  imageName: string;
  alt: string;
  testid?: string;
  style?: React.CSSProperties;
  /** v0.8.0B / P5 (Spez §3 B-22, Inline-Styles raus): additiv neben `style` —
   * der Aufrufer bringt sein Aussehen jetzt meist über eine Klasse mit. */
  className?: string;
}) {
  // A1521: Alle Anzeigen desselben Bilds teilen es sich, und nach einem Austausch der Datei kommt das neue.
  const { url, fehler } = useGeholtesBild(jobId, imageName);

  if (fehler) {
    return (
      <div
        data-testid={testid ? `${testid}-fehler` : undefined}
        className={className}
        style={{ ...style, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, color: 'var(--k-danger)', border: '1px dashed var(--k-line-strong)', minHeight: 60 }}
      >
        Bild nicht ladbar
      </div>
    );
  }
  if (!url) {
    // Fortschritt am Ort (Owner 06.10.2026): das Holen hat keine Zahl (ein Blob in einem Stück), darum eine
    // unbestimmte Leiste mit Worten statt «lädt …» — sie atmet, statt einen Anteil vorzutäuschen (Regel G6).
    return (
      <div
        data-testid={testid ? `${testid}-laedt` : undefined}
        className={className}
        style={{ ...style, display: 'flex', alignItems: 'center', minHeight: 60, padding: '0 var(--k-s3)', border: '1px dashed var(--k-line)' }}
      >
        <KWarteOrt form="leiste" text="Bild wird geholt" style={{ width: '100%' }} />
      </div>
    );
  }
  return <img src={url} alt={alt} data-testid={testid} className={className} style={style} />;
}
