# Lizenzprüfung Gewichte · was der Abruf holen kann, und unter welchen Bedingungen

Stand 19.12.2026, Auftrag A1200 («Gewichte lizenzgeprüft»), Basis `fab/visbox/int-0377-vorab`
(Kopf d7537b53). Dies ist eine technische Aufstellung, keine Rechtsberatung. Lizenztexte sind
zitiert, nicht ausgelegt. Urteile «Owner-Frage» entscheidet der Owner (Owner-Tor Lizenzen); die Owner-Entscheide vom
19.12.2026 (Code-Lizenz, Abruf von Qwen-Image-2.1) sind in den Abschnitten 6 und 7 eingetragen.

## 0 · Was hier gemacht wurde, und was nicht

- **Gegenstand:** jedes Modellgewicht, das ein Eintrag der drei Registries
  `src/aiimaging/backbone.py`, `src/aiimaging/einbetter.py` und `src/aiimaging/tiefenschaetzer.py`
  als ladbar führt (Definition in Abschnitt 1). Nicht Gegenstand: Python-Pakete
  (`LIZENZPRUEFUNG_LINUX_2026-12.md`), Binärdateien (`LIZENZPRUEFUNG_BINAER_2026-08-18.md`).
- **Geprüft am Original:** je Gewicht die Ablage auf Hugging Face über die öffentliche Schnittstelle
  `https://huggingface.co/api/models/<kennung>?blobs=true` (Revision, Dateiliste, Grössen,
  Prüfsummen, Zugangssperre), die Modellkarte `README.md` an genau dieser Revision (Front-Matter
  `license:` und Abschnitt zur Lizenz) und, wo die Ablage eine trägt, die Lizenzdatei an derselben
  Revision. Datum aller Prüfungen: 19.12.2026.
- **Nicht geprüft:** ob die Gewichte auf der Platte eines Geräts mit diesen Revisionen übereinstimmen
  (Messung am Gerät); die Lizenz der Trainingsdaten; Markenrechte.
- **Grösse** in GB (10^9 Byte) ist der **Ladeumfang**: die Dateien, die der Ladeweg braucht. Für
  ein diffusers-Verzeichnis die Ordner und Dateien aus `Backbone.dateien` (`model_index.json`,
  `transformer/`, `vae/`, `text_encoder/`, `tokenizer/` bzw. `processor/`), für ein ControlNet die
  eine Datei, die der Eintrag nennt, für Einbetter und Tiefenschätzer `model.safetensors`. In
  Klammern steht die Grösse der ganzen Ablage, wo sie abweicht.
- **Revision** ist der Commit der Ablage auf Hugging Face (40 Zeichen); bei einem Gewicht aus einer
  Datei steht zusätzlich die SHA-256 dieser Datei laut Ablage.

## 1 · Was «ladbar» heisst, und der Zählbefehl

Ladbar ist ein Gewicht, das ein Registry-Eintrag ohne Sonderschalter laden lässt:

- **backbone:** der Eintrag ist nicht stillgelegt (`stillgelegt is None`) und
  `ladefreigabe(name, umgebung={})["darf"]` ist wahr, also ohne `AIIMAGING_FORSCHUNGSMODELLE=1`.
  Das schliesst Einträge mit `lizenz_offen` ein (E128) und Forschungsmodelle aus. Gezählt werden
  `modell_id` und, falls gesetzt, `controlnet_id`.
- **einbetter:** `einbetter.waehle()` (nur zulässige).
- **tiefenschaetzer:** `tiefenschaetzer.waehle()` (nur zulässige).

Ein Gewicht, das zwei Einträge teilen (die Basis `Tongyi-MAI/Z-Image-Turbo` für `z-image-turbo` und
`z-image-turbo-union21`), zählt einmal. Zählbefehl, aus der Wurzel des Repos, ohne Netz:

```bash
python3 -I -c '
import sys; sys.path.insert(0, "src")
from aiimaging import backbone as b, einbetter as e, tiefenschaetzer as t
g = set()
for n, x in b.BACKBONES.items():
    if x.stillgelegt or not b.ladefreigabe(n, umgebung={})["darf"]: continue
    g.add(x.modell_id)
    if x.controlnet_id: g.add(x.controlnet_id)
g |= {x.modell_id for x in e.waehle()} | {x.modell_id for x in t.waehle()}
print(len(g))'
grep -cE '^\| G[0-9]+ \|' docs/LIZENZPRUEFUNG_GEWICHTE_2026-12.md
```

Beide Zahlen sind am Basis-Kopf **10**. Weicht die erste ab (ein neuer Eintrag, eine neue
Freigabe), fehlt in der Tabelle eine Zeile, und die Prüfung ist für dieses Gewicht nachzuholen.

## 2 · Ergebnis

Zehn ladbare Gewichte. Neun stehen unter Apache-2.0 oder MIT und sind zulässig; eines,
Qwen-Image-2.1, steht unter der Qwen Research License (nur Forschung oder Erprobung) und ist nach
Owner-Entscheid E128 zulässig mit Marke «Lizenz offen». Regel 1 der Repo-Regeln schliesst
Non-Commercial-Lizenzen aus; die Qwen Research License (nur nicht-kommerziell, §2a) fällt darunter.
Qwen-Image-2.1 ist deshalb **eine Ausnahme von Regel 1**, nur über E128 mit den drei Auflagen
(bestellbar, nie Vorgabe; Marke bis ins Ergebnis; «vor einer Veröffentlichung gelöst oder entfernt», für
den Abruf erfüllt durch O-20261219-08 («Vorab Standard, 1.0 auf Wahl») und O-20261222-02, Abschnitt 6
Punkt 3) eingebaut. Die neun übrigen Gewichte tragen keine Lizenz, die Regel 1 ausschliesst. Kein Gewicht ist
gated, und jede Lizenzangabe der Registries stimmt mit Modellkarte und Lizenzdatei überein. Kein Urteil «Owner-Frage» bei den Gewichten selbst; die zwei Fragen zum Abruf sind am 19.12.2026
entschieden (Abschnitte 6 und 7).

## 3 · Die Tabelle

| Nr | Name (Registry) | Quelle (offizielle Ablage) | Revision · Prüfsumme | GB | Lizenz laut Modellkarte · Lizenzdatei | geprüft | Urteil |
|---|---|---|---|---|---|---|---|
| G1 | Z-Image-Turbo (`z-image-turbo`, `z-image-turbo-union21`) | `Tongyi-MAI/Z-Image-Turbo` | f332072aa78be7aecdf3ee76d5c247082da564a6 | 32,85 (Ablage 32,90) | `license: apache-2.0` · keine Lizenzdatei in der Ablage | 2026-12-19 | zulässig |
| G2 | ControlNet Union 1.0 (`z-image-turbo`) | `alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union` | 01c794d57ff16844b24d0580471fa9d686e7a465 · Datei `Z-Image-Turbo-Fun-Controlnet-Union.safetensors` SHA-256 86c085c0d7853f12ce5183499934b54d08371c60f549c5a6b20615cd23989388 | 3,10 (Ablage 3,11) | `license: apache-2.0` · keine Lizenzdatei in der Ablage | 2026-12-19 | zulässig |
| G3 | ControlNet Union 2.1 (`z-image-turbo-union21`) | `alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union-2.1` | 5155fc56d17821007d6f62ac192c09e0f0e72016 · Datei `Z-Image-Turbo-Fun-Controlnet-Union-2.1-2602-8steps.safetensors` SHA-256 d1251cc7bc3486bc61d25c3be498ef394c31c85ddf4ee9137d2e933411f4a689 | 6,71 (Ablage 53,15) | `license: apache-2.0` · keine Lizenzdatei in der Ablage | 2026-12-19 | zulässig |
| G4 | Qwen-Image-Edit-2511 (`qwen-image-edit-2511`) | `Qwen/Qwen-Image-Edit-2511` | 6f3ccc0b56e431dc6a0c2b2039706d7d26f22cb9 | 57,70 (Ablage 57,72) | `license: apache-2.0`, Abschnitt «License Agreement»: «Qwen-Image is licensed under Apache 2.0.» · keine Lizenzdatei in der Ablage | 2026-12-19 | zulässig |
| G5 | FLUX.2 [klein] 4B (`flux2-klein-4b`) | `black-forest-labs/FLUX.2-klein-4B` | e7b7dc27f91deacad38e78976d1f2b499d76a294 | 15,98 (Ablage 23,74) | `license: apache-2.0`, Abschnitt «License»: «This model is licensed under the https://www.apache.org/licenses/LICENSE-2.0.» · `LICENSE.md`: Apache License 2.0 im Volltext | 2026-12-19 | zulässig |
| G6 | Qwen-Image-2.1 (`qwen-image-2.1`) | `Qwen/Qwen-Image-2.1` | d26bb61231c349cf6b7896fa83353113880e1ba3 | 33,13 | `license: other`, `license_name: qwen-research`, Abschnitt «License»: «This model is licensed under the Qwen Research License Agreement» · `LICENSE`: «Qwen RESEARCH LICENSE AGREEMENT», Release Date September 20, 2026 | 2026-12-19 | zulässig mit Marke Lizenz offen |
| G7 | SigLIP 2 base (`siglip2-base`) | `google/siglip2-base-patch16-224` | 75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2 · Datei `model.safetensors` SHA-256 612923381c76ec5a9bed335d1c48827e3f2e506ac31b044b63b2031fadee6a0b | 1,50 (Ablage 1,54) | `license: apache-2.0` · keine Lizenzdatei in der Ablage | 2026-12-19 | zulässig |
| G8 | DINOv2 base (`dinov2-base`) | `facebook/dinov2-base` | f9e44c814b77203eaa57a6bdbbd535f21ede1415 · Datei `model.safetensors` SHA-256 d73036b56966966d07975d696bde331762f37297e2f095de8cea0040c3aa0841 | 0,35 (Ablage 0,69) | `license: apache-2.0` · keine Lizenzdatei in der Ablage | 2026-12-19 | zulässig |
| G9 | OpenCLIP ViT-B/32 (`openclip-vit-b32`) | `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` | 1a25a446712ba5ee05982a381eed697ef9b435cf · Datei `model.safetensors` SHA-256 74813fbcdc750f235c9784c367ca1394d2a5c25eb0aac92761752ac239db7cff | 0,61 (Ablage 2,42) | `license: mit` · keine Lizenzdatei in der Ablage | 2026-12-19 | zulässig |
| G10 | Depth Anything V2 Small (`depth-anything-v2-small`) | `depth-anything/Depth-Anything-V2-Small-hf` | 5426e4f0f36572d16453bbda7a8389317b1bef99 · Datei `model.safetensors` SHA-256 3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70 | 0,10 | `license: apache-2.0` · keine Lizenzdatei in der Ablage | 2026-12-19 | zulässig |

Alle zehn Ablagen: öffentlich, `gated: false`. Quelle je Zeile: `https://huggingface.co/<Quelle>`.
Gegenprobe zur Registry: G3 trägt dieselbe SHA-256 (`d1251cc7…f4a689`) und dieselbe Grösse
(6 712 485 600 Byte), die `backbone.py` beim Eintrag `z-image-turbo-union21` aus der Messung
`auf-158 C` vermerkt.

## 4 · Auflagen und Lizenzhinweis vor dem Abruf, je Gewicht

Gemeinsam für die Apache-2.0-Gewichte (G1 bis G5, G7, G8, G10): Die Auflagen der Apache License 2.0
greifen bei **Weitergabe** («4. Redistribution»): «(a) You must give any other recipients of the Work
or Derivative Works a copy of this License», «(b) You must cause any modified files to carry
prominent notices stating that You changed the files», «(c) You must retain … all copyright, patent,
trademark, and attribution notices», «(d) If the Work includes a "NOTICE" text file …». Keine der
Ablagen trägt eine NOTICE-Datei. Eine Nutzungseinschränkung enthält die Lizenz nicht. Holt der Nutzer
die Gewichte selbst von der offiziellen Ablage, gibt Visbox nichts weiter; die Auflagen (a) bis (d)
werden erst wirksam, wenn Visbox Gewichte selbst ausliefert oder spiegelt.

Für MIT (G9): «The above copyright notice and this permission notice shall be included in all copies
or substantial portions of the Software.» Ebenfalls nur bei Weitergabe. Die Ablage von G9 trägt
keine Lizenzdatei; zitiert ist der Wortlaut der MIT License, die das Front-Matter `license: mit` nennt.

### G1 · Z-Image-Turbo
- **Nennung:** keine Pflicht beim Abruf; bei Weitergabe Lizenztext (Apache 4a).
- **Weitergabe:** erlaubt, mit Lizenztext und Änderungsvermerk (Apache 4a bis 4c).
- **Nutzungseinschränkung:** keine in der Lizenz.
- **Hinweissatz vor dem Abruf:** «Z-Image-Turbo von Tongyi-MAI, rund 32,9 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei.»

### G2 · ControlNet Union 1.0 (Z-Image-Turbo)
- **Nennung:** keine Pflicht beim Abruf; bei Weitergabe Lizenztext.
- **Weitergabe:** erlaubt, mit Lizenztext und Änderungsvermerk.
- **Nutzungseinschränkung:** keine in der Lizenz.
- **Hinweissatz vor dem Abruf:** «ControlNet Union für Z-Image-Turbo von alibaba-pai, rund 3,1 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei.»

### G3 · ControlNet Union 2.1 (Z-Image-Turbo)
- **Nennung:** keine Pflicht beim Abruf; bei Weitergabe Lizenztext.
- **Weitergabe:** erlaubt, mit Lizenztext und Änderungsvermerk.
- **Nutzungseinschränkung:** keine in der Lizenz.
- **Hinweissatz vor dem Abruf:** «ControlNet Union 2.1 für Z-Image-Turbo von alibaba-pai, eine Datei von rund 6,7 GB aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei.»

### G4 · Qwen-Image-Edit-2511
- **Nennung:** keine Pflicht beim Abruf; bei Weitergabe Lizenztext.
- **Weitergabe:** erlaubt, mit Lizenztext und Änderungsvermerk.
- **Nutzungseinschränkung:** keine in der Lizenz.
- **Hinweissatz vor dem Abruf:** «Qwen-Image-Edit-2511 von Qwen, rund 57,7 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei.»

### G5 · FLUX.2 [klein] 4B
- **Nennung:** keine Pflicht beim Abruf; bei Weitergabe Lizenztext (`LICENSE.md` der Ablage).
- **Weitergabe:** erlaubt, mit Lizenztext und Änderungsvermerk.
- **Nutzungseinschränkung:** keine in der Lizenz. Die Modellkarte hält fest: «Nothing contained in
  this Model Card should be interpreted as or deemed a restriction or modification to the license the
  model is released under.» Sie empfiehlt Filter («we encourage deployers to implement these
  mitigations when using the FLUX.2 [klein] 4B models»); das ist eine Empfehlung, keine Auflage.
  Unter «Out-of-Scope Use» führt die Karte eine Liste von Verboten («The model and its derivatives
  may not be used: …»), die sie selbst für nicht bindend erklärt (siehe das «Nothing contained …»
  oben); wie bei G9 eine Empfehlung der Herausgeber, hier genannt, damit sie nicht verschwiegen wird.
  Achtung Verwechslung: die 9B-Fassung derselben Familie steht unter einer Non-Commercial-Lizenz
  (Modellkarte, «Release decision»); `GROESSENGEBUNDENE_FAMILIEN` in `backbone.py` hält das fest.
- **Hinweissatz vor dem Abruf:** «FLUX.2 [klein] 4B von Black Forest Labs, rund 16,0 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0 (nur die 4B-Fassung): Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei.»

### G6 · Qwen-Image-2.1
- **Nennung:** bei Weitergabe Pflicht: Lizenztext beilegen (3a), geänderte Dateien kennzeichnen (3b)
  und in einer Notice-Datei den Satz «Qwen is licensed under the Qwen RESEARCH LICENSE AGREEMENT,
  Copyright (c) 2026 Hangzhou Tongyi Laboratory Technology Co., Ltd. All Rights Reserved.» (3c). Wird
  mit den Gewichten oder ihren Ergebnissen ein Modell trainiert, das weitergegeben wird, Pflicht zur
  Nennung «Built with Qwen» oder «Improved using Qwen» (4b). «Qwen» nicht als Hauptname eines
  Produkts (4c).
- **Weitergabe:** erlaubt nur «Subject to Section 2», also nur nicht-kommerziell, mit den Auflagen
  3a bis 3c.
- **Nutzungseinschränkung:** «to use, reproduce, distribute … the Materials FOR NON-COMMERCIAL
  PURPOSES ONLY» (2a), «"Non-Commercial" shall mean for research or evaluation purposes only» (1i);
  «You shall not use the Materials for any commercial purpose without obtaining a separate commercial
  license from us» (2b). Dazu Exportkontrolle (4a), Recht der Volksrepublik China und Gerichtsstand
  Hangzhou (8). Die Lizenz gilt durch blosse Nutzung als angenommen («By clicking to agree or by
  using or distributing any portion …»); die Laufzeit beginnt «upon your acceptance … or access to the
  Materials» (7a).
- **Weitere Pflichten und Folgen für den Nutzer beim Abruf:** Freistellung: «You will defend,
  indemnify and hold harmless us from and against any claim by any third party arising out of or
  related to your use or distribution of the Materials» (6d). Kündigung bei Verstoss, mit der Pflicht
  «delete and cease use of the Materials» (7b). Alle Rechte erlöschen bei einer Klage oder einem anderen
  Verfahren des Nutzers gegen den Herausgeber oder sonst jemanden, das geltend macht, die Materialien oder
  ihre Ausgaben verletzten Schutzrechte des Nutzers (eigene oder von ihm lizenzierbare), ab dem Tag der
  Einleitung (5c): «If you commence a lawsuit or other proceedings (including a cross-claim or counterclaim in a lawsuit) against us or any entity alleging that the Materials or any output therefrom, or any part of the foregoing, infringe any intellectual property or other right owned or licensable by you, then all licenses granted to you under this Agreement shall terminate as of the date such lawsuit or other proceeding is commenced or brought.»
- **Urteil:** zulässig mit Marke Lizenz offen; Ausnahme von Regel 1 nur über E128, Auflage 3 für den
  Abruf erfüllt durch O-20261219-08 und O-20261222-02.
- **Hinweissatz vor dem Abruf:** «Qwen-Image-2.1 von Qwen, rund 33,1 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz offen: Qwen Research License, nur für Forschung oder Erprobung, keine kommerzielle Nutzung ohne eigene Lizenz des Herausgebers; mit dem Abruf gilt diese Lizenz als angenommen, und du stellst den Herausgeber von Ansprüchen Dritter aus deiner Nutzung frei; bei einem Verstoss endet das Recht, und die Gewichte sind zu löschen. Bilder aus diesem Modell tragen die Marke «Lizenz offen» und sind nicht zur Veröffentlichung freigegeben. Ab der öffentlichen Visbox 1.0 ist Qwen-Image-2.1 nur auf ausdrückliche Wahl und mit Lizenzhinweis abrufbar.»

### G7 · SigLIP 2 base
- **Nennung:** keine Pflicht beim Abruf; bei Weitergabe Lizenztext.
- **Weitergabe:** erlaubt, mit Lizenztext und Änderungsvermerk.
- **Nutzungseinschränkung:** keine in der Lizenz.
- **Hinweissatz vor dem Abruf:** «SigLIP 2 base von Google, rund 1,5 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei.»

### G8 · DINOv2 base
- **Nennung:** keine Pflicht beim Abruf; bei Weitergabe Lizenztext.
- **Weitergabe:** erlaubt, mit Lizenztext und Änderungsvermerk.
- **Nutzungseinschränkung:** keine in der Lizenz. Nicht zu verwechseln mit DINOv3 desselben
  Herausgebers (Sonderlizenz, in `einbetter.py` ausgeschlossen).
- **Hinweissatz vor dem Abruf:** «DINOv2 base von Meta, rund 0,35 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei.»

### G9 · OpenCLIP ViT-B/32 (LAION-2B)
- **Nennung:** bei Weitergabe Urheberhinweis und Lizenztext (MIT).
- **Weitergabe:** erlaubt, mit Urheberhinweis und Lizenztext.
- **Nutzungseinschränkung:** keine in der Lizenz. Die Modellkarte rät, Abschnitt «Out-of-Scope Use»:
  «**Any** deployed use case of the model - whether commercial or not - is currently out of scope.»
  und schliesst Überwachung und Gesichtserkennung aus. Das ist eine Empfehlung der Herausgeber, keine
  Lizenzauflage; sie steht hier, damit sie beim Abruf nicht verschwiegen wird.
- **Hinweissatz vor dem Abruf:** «OpenCLIP ViT-B/32 von LAION, rund 0,6 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz MIT: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt Urheberhinweis und Lizenztext bei. Die Herausgeber raten vom Einsatz in ausgelieferten Anwendungen ohne eigene Prüfung ab.»

### G10 · Depth Anything V2 Small
- **Nennung:** keine Pflicht beim Abruf; bei Weitergabe Lizenztext.
- **Weitergabe:** erlaubt, mit Lizenztext und Änderungsvermerk.
- **Nutzungseinschränkung:** keine in der Lizenz. Nur diese Grösse ist Apache-2.0; Base, Large und
  Giant stehen unter CC-BY-NC-4.0 und sind in `tiefenschaetzer.py` ausgeschlossen.
- **Hinweissatz vor dem Abruf:** «Depth Anything V2 Small, rund 0,1 GB, aus der offiziellen Ablage auf Hugging Face. Lizenz Apache-2.0: Nutzung frei, auch kommerziell; wer die Gewichte weitergibt, legt den Lizenztext bei.»

## 5 · Nicht ladbar und darum nicht gezählt

Diese Einträge stehen in den Registries, sind aber ohne Sonderschalter nicht ladbar; der Abruf darf
sie nicht anbieten. Lizenzen laut Registry, hier nicht neu geprüft.

- `qwen-image-2512` (Basis und ControlNet): stillgelegt (Owner-Entscheid 29.09.2026).
- `sdxl-juggernaut` (CreativeML OpenRAIL-M), `sd35-large` (Stability AI Community License):
  `ladefreigabe` sagt `darf: False`.
- `flux1-dev`, `flux2-dev`: Non-Commercial, ausgeschlossen (Regel 1).
- `flux3-image-klein`: Forschungsmodell, nur mit `AIIMAGING_FORSCHUNGSMODELLE=1` am Heimrechner;
  nie Teil eines Abrufs für Nutzer.
- Einbetter `dinov3`: Sonderlizenz, ausgeschlossen.
- Tiefenschätzer `depth-anything-v2-base`, `-large`, `-giant`: CC-BY-NC-4.0, ausgeschlossen.

## 6 · Befunde für den Abruf

1. **Menge.** Schon der Vorgabeweg (G1, G2, G7, G10) umfasst rund 37,6 GB; alle zehn Gewichte rund
   152 GB. `packaging/linux/HINWEIS-LIZENZEN.txt` nennt «Die Modellgewichte (rund 10 GB)». Die Zahl
   ist dort nachzuführen (ausserhalb dieses Auftrags, gemeldet).
2. **G3 aus einer Ablage mit zehn Dateien.** Die Ablage hält 53,15 GB in zehn Fassungen; der Abruf muss
   genau die eine Datei holen, die `backbone.py` nennt, sonst lädt er das Achtfache.
3. Ab der öffentlichen Visbox 1.0 ist Qwen-Image-2.1 nur auf ausdrückliche Wahl und mit Lizenzhinweis
   abrufbar (O-20261219-08). Der Owner hat festgehalten (O-20261222-02), dass dies E128 Auflage 3 für den
   Abruf erfüllt: Visbox liefert das Gewicht nicht aus, der Nutzer holt es selbst und sieht vorher die
   Lizenz.

## 7 · Code-Lizenz

- **Heute:** `LICENSE` ist die Apache License, Version 2.0, January 2004 (Volltext, 202 Zeilen);
  `NOTICE` Zeile 4: «Dieses Produkt steht unter der Apache License 2.0 (siehe LICENSE).»
- **Verträglich mit allen zehn Gewichten: ja.** Visbox liefert keine Gewichte aus (Linux-Paket:
  «Keine Modellgewichte»); der Nutzer holt sie von der offiziellen Ablage, und die Lizenz jedes
  Gewichts regelt dessen Nutzung, nicht die des Codes. Keine der zehn Lizenzen verlangt, dass Code,
  der ein Gewicht lädt, unter einer bestimmten Lizenz steht (kein Copyleft). Apache-2.0 und MIT
  der neun freien Gewichte sind mit Apache-2.0 des Codes ohnehin gleichlaufend. Die Qwen Research
  License (G6) schränkt die Nutzung der Gewichte ein, nicht die Lizenz des Codes; der Code bleibt
  Apache-2.0, und die Einschränkung trägt die Marke «Lizenz offen» (E128).
- **Grenze:** Liefert Visbox einmal Gewichte selbst aus oder spiegelt sie, greifen die Auflagen der
  Weitergabe aus Abschnitt 4 (Lizenztexte beilegen, bei G6 zusätzlich die Notice-Zeile aus 3c), und
  G6 dürfte dann nur nicht-kommerziell weitergegeben werden.
- **Entscheid (Owner, 19.12.2026):** Code-Lizenz Apache-2.0 bleibt; keine Änderung nötig.

## Quellen

Alle abgerufen am 19.12.2026, je an der Revision aus Abschnitt 3:
`https://huggingface.co/api/models/<kennung>?blobs=true`, `https://huggingface.co/<kennung>/resolve/<revision>/README.md`,
`https://huggingface.co/Qwen/Qwen-Image-2.1/resolve/d26bb61231c349cf6b7896fa83353113880e1ba3/LICENSE`,
`https://huggingface.co/black-forest-labs/FLUX.2-klein-4B/resolve/e7b7dc27f91deacad38e78976d1f2b499d76a294/LICENSE.md`.
Im Repo: `src/aiimaging/backbone.py`, `src/aiimaging/einbetter.py`, `src/aiimaging/tiefenschaetzer.py`,
`src/aiimaging/lizenzquelle.py`, `LICENSE`, `NOTICE`, `docs/LIZENZPRUEFUNG_2026-08-18.md`,
`docs/LIZENZPRUEFUNG_BINAER_2026-08-18.md`, `packaging/linux/HINWEIS-LIZENZEN.txt`.
