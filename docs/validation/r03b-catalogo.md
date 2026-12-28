# R03b, il catalogo a cartelle nel recupero

Misura del 28 dicembre 2026 sul codice del commit `dd67cf9`, con i 151 casi `dev` e una copia dell'indice (590 risorse) per variante. Catalogo congelato: 30 schede. **Decisione: resta spento (`FSR_DIRECTORY_MODE=off`).**

Varianti: D0 senza tabella; D1 concetti e alias piatti; D2 contesto ereditato dalle cartelle, solo riordino; D3 come D2 più risorse del ramo (`FSR_DIRECTORY_EXTEND=1`); D4 come D2 con percorsi scambiati tra risorse dello stesso tipo.

Celle: italiano / inglese. FP = risposte a richieste negative. Fuori etichetta = nomi non attesi per caso. Byte = contesto consegnato in totale.

## Tutti i 151 casi

| Variante | top1 | top3 | composte | FP | fuori etichetta | p95 ms, due corse | byte | liste diverse da D0 |
|---|---|---|---|---|---|---|---|---|
| D0 | 26/37, 22/23 | 26/37, 22/23 | 4/21, 6/20 | 1/28, 1/22 | 0,942 / 1,123 | 134, 302 | 399950 | — |
| D1 | 26/37, 22/23 | 26/37, 22/23 | 4/21, 6/20 | 1/28, 1/22 | 0,942 / 1,123 | 180, 136 | 394511 | 9 |
| D2 | 26/37, 22/23 | 26/37, 22/23 | 4/21, 6/20 | 1/28, 1/22 | 0,942 / 1,123 | 146, 166 | 394511 | 9 |
| D3 | 26/37, 22/23 | 26/37, 22/23 | 4/21, **7/20** | 1/28, 1/22 | 0,953 / 1,108 | 200, 149 | 386466 | 12 |
| D4 | 26/37, 22/23 | 26/37, 22/23 | 4/21, 6/20 | 1/28, 1/22 | 0,942 / 1,123 | 310, 155 | 399950 | 1 |

## I 39 casi in cui una risorsa attesa ha una scheda

| Variante | top1 | top3 | composte | FP | fuori etichetta | byte it, en |
|---|---|---|---|---|---|---|
| D0 e D4 | 8/9, 8/8 | 8/9, 8/8 | 2/12, 4/10 | nessun negativo | 1,857 / 1,667 | 48766, 141385 |
| D1 e D2 | 8/9, 8/8 | 8/9, 8/8 | 2/12, 4/10 | nessun negativo | 1,857 / 1,667 | 43327, 141385 |
| D3 | 8/9, 8/8 | 8/9, 8/8 | 2/12, **5/10** | nessun negativo | 1,905 / 1,611 | 43406, 133261 |

## Dimensione, tempi, sicurezza

- Tabella con tre indici: 110592 byte (245 righe; 168 in D1). Lettura delle schede, risoluzione e scrittura: 49-54 ms.
- Il modulo nuovo, misurato in ombra nel processo: 0,24 ms mediana, 1,1 ms al p95. Il p95 delle corse cambia con il carico della macchina (4 core, altri lavori in parallelo): non distingue le varianti.
- Spento, in ombra e `apply` senza tabella danno gli stessi byte dell'hook precedente in 151 casi su 151.

## Lettura

- Il riordino cambia 9 liste su 151 e **nessuna misura**: nessun caso singolo cambia primo posto; nelle composte le risorse erano già visibili o ancora assenti.
- **D1 è uguale a D2** (stesse liste): cartelle e alias ereditati non aggiungono nulla ai metadati piatti.
- D3 completa una composta inglese in più (+0,05, intervallo 0,00-0,15) e aggiunge un po' di rumore in italiano. Un caso solo non prova un vantaggio.
- **D4 non ottiene un vantaggio perché non ce n'è uno.** Cambia 1 lista invece di 9: il contesto giusto decide che cosa sale, ma qui non decide l'esito.
- Il calo di byte in italiano viene da un corpo in meno: chi sale grazie al catalogo non riceve il testo.

## Decisione secondo il piano

Nessuna variante supera la regola di attivazione: manca un vantaggio su D0 e D1, e non c'è un set separato. Poiché D1 equivale a D2 e, salvo un caso, a D3, le cartelle restano l'interfaccia di gestione e nel recupero bastano i metadati piatti. L'opzione resta disponibile per ripetere la prova con più schede.

## Limiti

- Corpus già consultato, etichette storiche non riviste: la misura è solo descrittiva. 30 schede coprono 39 casi.
- Scelte non misurate a parte: l'azione da sola non sposta nulla; negazioni, alternative, due azioni e percorso composto saltano il catalogo.
- AC-06 resta aperto: nessuna prova in un client reale.
