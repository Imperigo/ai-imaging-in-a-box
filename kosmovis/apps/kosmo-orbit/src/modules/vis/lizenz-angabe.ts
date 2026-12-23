/**
 * A0608 «Qwen bleibt markiert» (G-A0521 R2 M4): die Lizenzangabe am Bild als Blatt-Modul. Diese Datei holt
 * keinen Wert aus einem anderen Modul, nur Typen; `vis-jobs.ts` und `varianten-diff.ts` holen die Ableitung
 * und die Liste von hier und reichen sie weiter. So entsteht kein Wert-Kreis (vorher: `vis-jobs.ts` holte
 * `lizenzAngabeDesLaufs` aus `varianten-diff.ts`, das selbst Werte aus `vis-jobs.ts` holt).
 */
import type { Bildwerkzeug } from './vis-jobs';

/**
 * P-LIZENZMARKE Schritt 2 (Owner-Entscheid E154 (4), 06.10.2026: «Anzeigen,
 * nicht sperren»): was ein Bild ueber die Lizenz des Modells sagt, mit dem es
 * gerechnet wurde. Dieselben drei Felder stehen am Lauf (`NodeLauf`) und an
 * der Kuratier-Quelle; `lizenzAusQuelle` liest sie aus beiden Formen.
 */
export interface LizenzAngabe {
  lizenzOffen?: boolean | undefined;
  engineUsed?: string | undefined;
  engineLicense?: string | undefined;
}

/**
 * A0501 «Lizenz offen sichtbar»: die Bildwerkzeuge, deren Lizenz offen ist (Qwen-Image 2.1, FLUX.1-Krea-dev,
 * SDXL / Juggernaut). Die Begründung je Modell und die Owner-Entscheide (O2 «vor einem Verkauf ausblenden»,
 * Owner 20.11.2026 18:48 UTC zu SDXL / Juggernaut) stehen an `LIZENZ_OFFEN_BILDWERKZEUGE` in `vis-jobs.ts`,
 * das genau diese Liste weiterreicht. Seit A0608 liegt sie hier, damit die Ableitung ohne Rückimport auskommt.
 */
export const LIZENZ_OFFEN_BILDWERKZEUGE = ['qwen-image-2.1', 'flux-krea', 'sdxl'] as const satisfies readonly Bildwerkzeug[];

/**
 * Die Namen der Bildwerkzeuge, wie sie die Auswahl «Bildwerkzeug» zeigt (`BILDWERKZEUG_TEXTE` in `vis-jobs.ts`).
 * Hier nur der Name, ohne Hinweis; ein `Record` über alle Werkzeuge: kommt im Vertrag eines dazu, bricht die
 * Typprüfung. Gleichlauf mit `BILDWERKZEUG_TEXTE` bewacht `a0608-qwen-bleibt-markiert.test.tsx`.
 */
export const BILDWERKZEUG_NAMEN: Readonly<Record<Bildwerkzeug, string>> = {
  'z-image-turbo': 'Z-Image Turbo',
  sdxl: 'SDXL / Juggernaut',
  'flux2-klein': 'FLUX.2 [klein]',
  qwen: 'Qwen-Image-Edit',
  'flux-krea': 'FLUX.1-Krea-dev',
  'qwen-image-2.1': 'Qwen-Image 2.1',
};

/**
 * A0501 «Lizenz offen sichtbar» (Owner-Entscheid O2, 20.11.2026 15:20 UTC): was die Marke ausser den drei
 * Feldern des Ergebnisses kennt — das BESTELLTE Bildwerkzeug des Laufs (`NodeLauf.backbone`) und seine
 * Stufe. Ein Lauf traegt beides, seit A0521 auch die Kuratier-Quelle (`quelleAusLauf`) und der gemerkte Lauf
 * nach dem Wiederoeffnen (`letzter-lauf.ts`, `varianten.ts`).
 */
export type LizenzDesLaufs = LizenzAngabe & {
  backbone?: string | undefined;
  stufe?: string | undefined;
};

type LizenzOffenesWerkzeug = (typeof LIZENZ_OFFEN_BILDWERKZEUGE)[number];

/**
 * A0609 «Marke auf jedem Weg» (G-A0521 R2 B1, A0521 B5; Owner «Lizenz streng» 20.11.2026 14:45 UTC): der Lizenzsatz
 * der Gewichte eines Bildwerkzeugs mit offener Lizenz, nur aus belegten Angaben. Steht ein Werkzeug nicht hier, gibt
 * es keinen Satz (nichts erfinden). Die Marke «Lizenz offen» bleibt (Owner 20.11.2026 18:48 UTC); der Satz erklärt
 * sie, er hebt sie nicht auf.
 *
 * SDXL / Juggernaut, Belege (Zitat und Fundstelle: Zentrale `anhang/20261121-A0609/LIZENZ-BELEG.md`):
 * - Gewichte: Modellkarte `RunDiffusion/Juggernaut-XL-v9` auf Hugging Face, Frontmatter `license: creativeml-openrail-m`,
 *   Abschnitt «Commercial Use»: «This model may not be deployed behind paid API services without explicit licensing.»
 *   Im Repo: `docs/MODEL_DOWNLOAD_MANIFEST.md` Abschnitt «JuggernautXL», Rückmeldung B28 §1; am Heim-PC liegt
 *   `juggernautXL_v9.safetensors` (`docs/HOMEPC-RENDER-WORKER.md`). Für andere Juggernaut-Gewichte liegt kein Beleg
 *   vor: «ungeklärt».
 * - Grundmodell: Modellkarte `stabilityai/stable-diffusion-xl-base-1.0`, «License: CreativeML Open RAIL++-M License»
 *   (Frontmatter `license: openrail++`); im Repo `docs/MODEL_DOWNLOAD_MANIFEST.md`, Zeile SDXL-Base.
 */
export const LIZENZ_DER_GEWICHTE: Readonly<Partial<Record<LizenzOffenesWerkzeug, string>>> = {
  sdxl:
    'Lizenz offen: Gewichte JuggernautXL v9 CreativeML Open RAIL-M, nicht hinter bezahlten Diensten ohne eigene Lizenz; ' +
    'andere Juggernaut-Gewichte ungeklärt; Grundmodell SDXL CreativeML Open RAIL++-M',
};

function istLizenzOffenesWerkzeug(id: string | undefined): id is LizenzOffenesWerkzeug {
  return id !== undefined && (LIZENZ_OFFEN_BILDWERKZEUGE as readonly string[]).includes(id);
}

/** Kleinbuchstaben und Ziffern, sonst nichts: «black-forest-labs/FLUX.1-Krea-dev» und «flux1-krea-dev» vergleichbar. */
const schreibweise = (s: string): string => s.toLowerCase().replace(/[^a-z0-9]/g, '');

/**
 * A0521 R2 (G-A0521 M3/B3): was die Gegenseite ohne KI-Schritt als `engine_used` meldet. Der Vertrag
 * (`render-scene.ts`, `vis.skip`): «Nur Grundlage», «nur Cycles» und die Strichzeichnung liefern das Cycles-Bild
 * mit `engine_used: 'cycles'`. Ein solches Bild hat kein Bildmodell und darum nie eine offene Lizenz.
 */
const OHNE_BILDMODELL = ['cycles'] as const;

/**
 * A0521 R2 (G-A0521 M3/B2, Lizenz streng): Teile eines gemeldeten Modellnamens, an denen ein Modell mit offener
 * Lizenz auch in fremder Schreibweise zu erkennen ist (Hub-Pfad, GGUF-Datei, Gewichtsname). Nur fuer die Liste
 * `LIZENZ_OFFEN_BILDWERKZEUGE`; ein freies Modell wird nur an seinem vollen Namen erkannt.
 */
const OFFEN_ERKENNUNG: Readonly<Record<LizenzOffenesWerkzeug, readonly string[]>> = {
  // A0608 R2 (G-A0608 B1, im Zweifel Marke): auch «qwen-image-v2.1» und «qwen2.1» (jede Schreibung, `schreibweise`).
  'qwen-image-2.1': ['qwenimage21', 'qwenimagev21', 'qwen21', 'qwenv21'],
  'flux-krea': ['krea'],
  sdxl: ['juggernaut'],
};

/**
 * Welches Modell `engine_used` nennt: ein Werkzeug mit offener Lizenz, ein bekannt freies (oder gar keines:
 * `cycles`), oder `undefined`, wenn der Name keinem bekannten Modell zuzuordnen ist.
 *
 * A0608 (Owner «Lizenz streng» 20.11.2026 14:45 UTC, G-A0521 R2 M1): jedes Werkzeug aus der Liste gilt als offen,
 * auch Qwen-Image 2.1. Dass die Gegenseite die Marke fuer Qwen-Image 2.1 sonst selbst meldet, macht ein Bild ohne
 * diese Meldung nicht frei (das Antwortblatt F2 «fehlt = frei» gilt fuer die Marke am Bild nicht mehr); die Marke
 * haengt nicht davon ab, ob der Arbeiter `engine_license_open` liefert, noch davon, ob ein Werkzeug bestellt war.
 */
function gerechnetesModell(engineUsed: string | undefined): { offen: LizenzOffenesWerkzeug } | 'frei' | undefined {
  const roh = engineUsed?.trim();
  if (!roh) return undefined;
  const ganz = schreibweise(roh);
  const letzt = schreibweise(roh.split('/').pop() ?? roh);
  const formen = [ganz, letzt];
  if (formen.some((f) => (OHNE_BILDMODELL as readonly string[]).includes(f))) return 'frei';
  for (const id of LIZENZ_OFFEN_BILDWERKZEUGE) {
    const namen = [schreibweise(id), schreibweise(BILDWERKZEUG_NAMEN[id])];
    if (formen.some((f) => namen.includes(f) || OFFEN_ERKENNUNG[id].some((t) => f.includes(t)))) return { offen: id };
  }
  for (const id of Object.keys(BILDWERKZEUG_NAMEN) as Bildwerkzeug[]) {
    if (istLizenzOffenesWerkzeug(id)) continue;
    const namen = [schreibweise(id), schreibweise(BILDWERKZEUG_NAMEN[id])];
    if (formen.some((f) => namen.includes(f))) return 'frei';
  }
  return undefined;
}

/**
 * A0608 R2 (G-A0608 M1, Owner-Entscheid L4-18 = A, 21.10.2026): der Name, den die ABGELEITETE Marke traegt. Fuer
 * Qwen-Image 2.1 die Kennung, wie sie die Gegenseite mit Flag meldet (`engine_used: 'qwen-image-2.1'`); daraus macht
 * `lizenzModellName` den Owner-Wortlaut «Qwen-Image-2.1», und Satz, Grund, Kurzhilfe und Blatt-Feld `modell` sind mit
 * und ohne Flag gleich. Fuer FLUX.1-Krea-dev und SDXL / Juggernaut gibt es keinen Owner-Wortlaut: der Name der Auswahl.
 */
const MARKEN_NAME: Readonly<Record<LizenzOffenesWerkzeug, string>> = {
  'qwen-image-2.1': 'qwen-image-2.1',
  'flux-krea': BILDWERKZEUG_NAMEN['flux-krea'],
  sdxl: BILDWERKZEUG_NAMEN.sdxl,
};

/**
 * A0608 R2 (G-A0608 B1, Owner «Lizenz streng»: im Zweifel Marke): ist der gemeldete Name nur ein Praefix oder der
 * Familienname des BESTELLTEN offenen Werkzeugs («qwen», «comfyui/qwen», «flux», jede Schreibung), ist er ein Zweifel
 * und kein Beleg fuer ein freies Modell; Regel 4 greift dann nicht. Ein voller freier Name («Qwen-Image-Edit»,
 * «Z-Image Turbo») schlaegt das Bestellte weiter.
 */
function nurFamilieDesBestellten(engineUsed: string | undefined, bestellt: LizenzOffenesWerkzeug): boolean {
  const roh = engineUsed?.trim();
  if (!roh) return false;
  const formen = [schreibweise(roh), schreibweise(roh.split('/').pop() ?? roh)].filter(Boolean);
  const namen = [schreibweise(bestellt), schreibweise(BILDWERKZEUG_NAMEN[bestellt])];
  return formen.some((f) => namen.some((n) => n.startsWith(f)));
}

/** Nur die drei Lizenzfelder (G-A0521 B7): Bildwerkzeug und Stufe reisen nicht in die Angabe weiter. */
function nurAngabe(l: LizenzDesLaufs): LizenzAngabe {
  return {
    ...(l.lizenzOffen !== undefined ? { lizenzOffen: l.lizenzOffen } : {}),
    ...(l.engineUsed !== undefined ? { engineUsed: l.engineUsed } : {}),
    ...(l.engineLicense !== undefined ? { engineLicense: l.engineLicense } : {}),
  };
}

/**
 * A0501, seit A0521 R2 und A0608 streng: die Lizenzangabe, die die Marke zeigt. Reine Funktion, kein React.
 *
 * 1. Meldet die Gegenseite die offene Lizenz (`engine_license_open: true`, heute Qwen-Image-2.1), gilt sie
 *    unveraendert.
 * 2. Ein Bild ohne KI-Schritt traegt keine abgeleitete Marke: «Grundlage rendern» (`stufe: 'grundlage'`) und ein
 *    Ergebnis mit `engine_used: 'cycles'` («nur Cycles», Strichzeichnung).
 * 3. Nennt `engine_used` ein Modell aus `LIZENZ_OFFEN_BILDWERKZEUGE` (Qwen-Image 2.1, FLUX.1-Krea-dev,
 *    SDXL / Juggernaut; jede bekannte Schreibweise), steht die Marke mit diesem Modell, gleich was bestellt war
 *    und gleich ob die Gegenseite `engine_license_open` meldet, auch am Record allein ohne bestelltes Werkzeug
 *    (A0608, Owner «Lizenz streng», Steuerung 21.11.2026 18:00 UTC).
 * 4. Nennt `engine_used` ein bekannt freies Modell, gilt das gerechnete: keine abgeleitete Marke. Ausnahme
 *    (A0608 R2, im Zweifel Marke): ist der Name nur Praefix oder Familie des bestellten offenen Werkzeugs
 *    («qwen» bei bestelltem Qwen-Image 2.1), gilt Regel 5.
 * 5. Sonst (kein oder ein unbekannter Name, Owner «Lizenz streng»): die Marke aus dem BESTELLTEN Bildwerkzeug,
 *    wenn es in `LIZENZ_OFFEN_BILDWERKZEUGE` steht.
 *
 * Die abgeleitete Marke traegt `MARKEN_NAME` (A0608 R2: fuer Qwen die Kennung, damit der Owner-Wortlaut L4-18 mit
 * und ohne Flag gleich steht). Eine Lizenzangabe wird nicht erfunden; nur eine gemeldete `engine_license` steht in
 * der Kurzhilfe.
 */
export function lizenzAngabeDesLaufs(lizenz: LizenzDesLaufs | null | undefined): LizenzAngabe | null | undefined {
  if (!lizenz) return lizenz;
  if (lizenz.lizenzOffen === true || lizenz.stufe === 'grundlage') return nurAngabe(lizenz);
  const gerechnet = gerechnetesModell(lizenz.engineUsed);
  const bestellt = istLizenzOffenesWerkzeug(lizenz.backbone) ? lizenz.backbone : undefined;
  if (gerechnet === 'frei' && !(bestellt && nurFamilieDesBestellten(lizenz.engineUsed, bestellt))) return nurAngabe(lizenz);
  const werkzeug = (gerechnet !== 'frei' ? gerechnet?.offen : undefined) ?? bestellt;
  if (!werkzeug) return nurAngabe(lizenz);
  return {
    lizenzOffen: true,
    engineUsed: MARKEN_NAME[werkzeug],
    ...(lizenz.engineLicense !== undefined ? { engineLicense: lizenz.engineLicense } : {}),
  };
}
