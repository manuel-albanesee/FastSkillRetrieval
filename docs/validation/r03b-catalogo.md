# R03b, il catalogo a cartelle nel recupero

Misura del 28 dicembre 2026 sul codice del commit `149ca49`, con i 151 casi `dev` e un indice di 590 risorse. Catalogo a copertura completa: 590 schede, le 30 precedenti più 560 generate da modello dal solo nome e descrizione, da autori senza accesso ai casi e non riviste da una persona. **Decisione: resta spento (`FSR_DIRECTORY_MODE=off`).**

Varianti: D0 senza tabella; D1 concetti e alias piatti; D2 contesto ereditato dalle cartelle, solo riordino; D2x30 come D2 con le sole 30 schede originali; D3 come D2 più risorse del ramo (`FSR_DIRECTORY_EXTEND=1`); D4 come D2 con percorsi scambiati tra risorse dello stesso tipo.

Celle: italiano / inglese. FP = risposte a richieste negative. Fuori etichetta = nomi non attesi per caso.

## Tutti i 151 casi

| Variante | top1 | top3 | composte | FP | fuori etichetta | errori | liste diverse da D0 |
|---|---|---|---|---|---|---|---|
| D0 | 26/37, 22/23 | 26/37, 22/23 | 20/21, 20/20 | 1/28, 1/22 | 0,500 / 0,446 | 0 | — |
| D2x30 | 26/37, 22/23 | 26/37, 22/23 | 20/21, 20/20 | 1/28, 1/22 | 0,500 / 0,446 | 0 | 0 |
| D1 | 26/37, **20/23** | 26/37, 22/23 | 20/21, 20/20 | 1/28, 1/22 | 0,500 / 0,446 | 0 | 3 |
| D2 | 26/37, **20/23** | 26/37, 22/23 | 20/21, 20/20 | 1/28, 1/22 | 0,500 / 0,446 | 0 | 3 |
| D3 | 26/37, **20/23** | 26/37, 22/23 | 20/21, 20/20 | 1/28, 1/22 | 0,512 / 0,477 | 0 | 6 |
| D4 | 26/37, 22/23 | 26/37, 22/23 | 20/21, 20/20 | 1/28, 1/22 | 0,500 / 0,446 | 0 | 0 |

## Casi persi (D1, D2, D3, in inglese)

| Caso | Passa davanti | Risorsa attesa |
|---|---|---|
| `confirmation:23` | `cmd--cpp-build` | `agent--cpp-build-resolver` |
| `confirmation:29` | `platform-factory` | `docker-patterns` |

## Dimensione e tempi

- Tabella: 3846 righe con 590 schede, 245 con 30.
- Selezione su dati finti, a macchina carica, p95: `apply` 0,76 ms, `extend` 5,3 ms.
- Il p95 delle corse (128-162 ms) è stato preso a macchina carica: non va usato per confronti.
- Dopo la misura le schede semplici sono lette con libyaml: lettura delle 590 schede da circa 480 a 175 ms (mediana), con lo stesso risultato.

## Lettura e decisione

- **Nessuna variante migliora D0.** Con la copertura completa D1, D2 e D3 perdono due primi posti in inglese; le risorse attese restano nelle prime tre.
- Le cartelle non aggiungono nulla ai metadati piatti: D1 e D2 hanno gli stessi risultati.
- La regola di attivazione del piano non è soddisfatta: il catalogo resta spento. Le cartelle restano l'interfaccia di gestione.

## Limiti

- Set già consultato, con 23-37 casi singoli per lingua: la misura è solo descrittiva.
- Schede senza revisione umana.
- AC-06 resta aperto: nessuna prova in un client reale.

## Storico: misura con 30 schede

Sul commit `dd67cf9`, con gli stessi 151 casi. Il codice è diverso: i valori non si confrontano con quelli sopra.

| Variante | top1 | top3 | composte | FP | fuori etichetta | p95 ms, due corse | byte | liste diverse da D0 |
|---|---|---|---|---|---|---|---|---|
| D0 | 26/37, 22/23 | 26/37, 22/23 | 4/21, 6/20 | 1/28, 1/22 | 0,942 / 1,123 | 134, 302 | 399950 | — |
| D1 | 26/37, 22/23 | 26/37, 22/23 | 4/21, 6/20 | 1/28, 1/22 | 0,942 / 1,123 | 180, 136 | 394511 | 9 |
| D2 | 26/37, 22/23 | 26/37, 22/23 | 4/21, 6/20 | 1/28, 1/22 | 0,942 / 1,123 | 146, 166 | 394511 | 9 |
| D3 | 26/37, 22/23 | 26/37, 22/23 | 4/21, **7/20** | 1/28, 1/22 | 0,953 / 1,108 | 200, 149 | 386466 | 12 |
| D4 | 26/37, 22/23 | 26/37, 22/23 | 4/21, 6/20 | 1/28, 1/22 | 0,942 / 1,123 | 310, 155 | 399950 | 1 |

Le 30 schede coprivano 39 casi. Il riordino cambiava 9 liste senza spostare alcuna misura, D1 era uguale a D2 e D3 completava una composta inglese in più. La decisione era la stessa.
