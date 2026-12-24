# LoRA-Versuch: lernt das Modell einen Stil, und bleibt es dasselbe Haus?

Owner-Entscheid 23./24.12.2026. Erster Trainingslauf dieses Projekts. Ergebnis geht in Kapitel 4.6.
**Dieser Plan steht vor dem Lauf fest.** Abweichungen werden im Ergebnis genannt.

**Bilder.** `kartonmodelle.py` erzeugt 32 Bilder (1024 x 1024, 256 Proben). `k00` bis `k27` sind zum
Trainieren, `k28` bis `k31` bleiben draussen und dienen als Stilreferenz. Das «Haus am Hang» und
verwandte Formen kommen nicht vor.

**Training.** Grundlage Z-Image (Basis, Apache-2.0), nicht Turbo: Turbo ist verkürzt trainiert und
verliert beim Nachtrainieren seine acht Schritte. Rang 32, Lernrate 1e-4, 2800 Schritte (100 je Bild), Startwert 42, bf16.
Zwischenstände werden behalten, **gemessen wird der letzte**. Kein Aussuchen nach dem Ergebnis.

**Messung.** Haus am Hang, Kamera sSE, 1600 x 1000, Einstellungen wie `auf-20261024-347` T2,
Z-Image Turbo mit Union-ControlNet, Startwerte 1419242337, 7 und 11.

| Fall | Prompt | LoRA |
|---|---|---|
| A | wie Lauf 347 | keine (Kontrolle: muss 0.9698 beim ersten Startwert treffen) |
| B | Karton | keine (reicht der Prompt allein?) |
| C | Karton | Stärke 1.0 |
| D | Karton | Stärke 0.5 |

Karton-Prompt, wörtlich in B, C und D: `kartonmod cardboard architectural model, a two-storey house
on a slope, white card walls, brown kraft card upper floor, grey card roof, flat grey card base,
model trees, seen from eye level, plain grey background`

Je Bild: Gesamtwert gegen 0.65, IoU, ρ Maske, Kanten-Deckung gegen 0.25, Fensterprüfung, Stilnähe zu
`k28` bis `k31` (`stil_qa`), Zeit, Spitzenspeicher.

**Was der Versuch nicht zeigt.** Ein Stil, ein Haus, ein Rechner. Einen Kartonstil könnte man auch
direkt rendern; geprüft wird das Verfahren, nicht sein Nutzen im Büro. Gewichte und Bilder bleiben
auf dem Rechner, sie kommen nicht ins Repo.
