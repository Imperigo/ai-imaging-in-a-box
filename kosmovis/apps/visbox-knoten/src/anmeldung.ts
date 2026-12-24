/**
 * Visbox-eigen, A1627: das Kennwort dieses Fensters gilt nicht mehr.
 *
 * Nach zwei Absagen (401) hintereinander geht aus diesem Fenster keine Anfrage mehr an den Heim-PC, bis man
 * sich neu anmeldet; der Grund steht unten am Fenster. Ein Ausfall des Netzes oder ein Neustart ist keine
 * Absage. Dasselbe tut die Web-Seite (`oberflaeche/seite.html`), mit demselben Satz.
 */
export const SATZ_ABGEMELDET =
  'Der Heim-PC nimmt das Kennwort dieses Fensters nicht mehr an. Melde dich neu an. Was du hier eingetragen hast, bleibt stehen.';
const ABSAGEN_HOECHSTENS = 2;

export interface Anmeldung {
  holen: typeof fetch;
  /** Eine Anfrage am Riegel vorbei: Auf die Absage zeigt der Browser sein Anmeldefenster. */
  neuAnmelden: () => Promise<void>;
}

/** `zeige(null)` nimmt den Satz weg; `wieder` läuft, sobald der Heim-PC das Kennwort wieder annimmt. */
export function bewacheAnmeldung(netz: typeof fetch, zeige: (satz: string | null) => void, wieder: () => void): Anmeldung {
  let absagen = 0;
  const angenommen = (): void => {
    const war = absagen >= ABSAGEN_HOECHSTENS;
    absagen = 0;
    if (!war) return;
    zeige(null);
    wieder();
  };
  return {
    holen: async (...anfrage) => {
      if (absagen >= ABSAGEN_HOECHSTENS) {
        return new Response(JSON.stringify({ fehler: SATZ_ABGEMELDET }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      const antwort = await netz(...anfrage);
      if (antwort.status === 401) {
        absagen += 1;
        if (absagen === ABSAGEN_HOECHSTENS) zeige(SATZ_ABGEMELDET);
      } else if (antwort.ok) {
        angenommen();
      }
      return antwort;
    },
    neuAnmelden: async () => {
      try {
        const antwort = await netz('/api/fortschritt');
        if (antwort.ok) angenommen();
        else zeige(antwort.status === 401 ? SATZ_ABGEMELDET : 'Der Heim-PC antwortet gerade nicht richtig. Versuch es gleich noch einmal.');
      } catch {
        zeige('Der Heim-PC antwortet nicht. Versuch es gleich noch einmal.');
      }
    },
  };
}

/** Im Browser auf dem Visbox-Server. In der Mac-App meldet die App sich an, nicht die Seite. */
export function haengeAnmeldungAn(w: Window & typeof globalThis, wieder: () => void): void {
  let leiste: HTMLElement | null = null;
  const zeige = (satz: string | null): void => {
    if (satz === null) {
      leiste?.remove();
      leiste = null;
      return;
    }
    if (!leiste) {
      leiste = w.document.createElement('section');
      leiste.className = 'visbox-abgemeldet';
      leiste.setAttribute('role', 'alert');
      const knopf = w.document.createElement('button');
      knopf.type = 'button';
      knopf.className = 'k-btn k-btn-accent';
      knopf.textContent = 'Neu anmelden';
      knopf.addEventListener('click', () => {
        knopf.disabled = true;
        void wache.neuAnmelden().finally(() => (knopf.disabled = false));
      });
      leiste.append(w.document.createElement('p'), knopf);
      w.document.body.append(leiste);
    }
    leiste.querySelector('p')!.textContent = satz;
  };
  const wache = bewacheAnmeldung(w.fetch.bind(w), zeige, wieder);
  w.fetch = wache.holen;
}
