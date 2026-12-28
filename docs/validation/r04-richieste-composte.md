# R04: richieste con due azioni

Misure su `evaluations/release-v2/dev.json` (151 casi, catalogo di 590 risorse, nessun errore) e sulle 24 richieste nuove di `tests/fixtures/r04-compound.json` (12 IT, 12 EN). "Completa" vuol dire che si vede una risorsa adatta per ciascuna azione.

## Che cosa è stato adottato
- La richiesta si divide in due clausole solo se entrambe chiedono una risorsa (tipo al singolare, oppure verbo, tecnologia e azioni diverse). Alternative, spiegazioni, plurali e citazioni non si dividono.
- Per ogni clausola si prendono i primi 10 candidati del suo tipo, senza tagli, e si sceglie il primo con prove sufficienti. Se le due azioni sono coperte non si aggiungono altre risorse.
- `FSR_CLAUSE_MODE=apply` è il predefinito (`shadow` registra soltanto, `off` torna a prima).
- Riceve il corpo anche una risorsa nuova che supera le soglie ordinarie nella sua clausola: sono 13 corpi nelle due prove, tutti pertinenti.

## Varianti provate (composte complete; "fuori" = nomi fuori etichetta per caso)
| Variante | IT dev (21) | EN dev (20) | IT nuove (12) | EN nuove (12) | fuori IT/EN dev |
|---|---|---|---|---|---|
| prima di R04 (e `off`) | 4 | 6 | 2 | 3 | 0,94 / 1,12 |
| primo eleggibile, con alternative | 19 | 20 | 8 | 9 | 0,70 / 0,82 |
| coppie congiunte (fino a 100) | 19 | 20 | 8 | 9 | 0,70 / 0,82 |
| senza alternative | 19 | 20 | 8 | 9 | 0,52 / 0,45 |
| più "Go" maiuscolo, parole del titolo, ammessi anche senza prove | 19 | 20 | 9 | 10 | 0,48 / 0,45 |
| **finale: ammessi solo con prove** | **20** | **20** | **9** | **10** | **0,50 / 0,45** |

Le coppie congiunte danno gli stessi nomi del primo eleggibile: scartate perché più complesse.

## Effetto finale
- Singole: top1 e top3 invariati (IT 26/37, EN 22/23). Negativi invariati (falsi positivi IT 1/28, EN 1/22).
- Migliorate: 16 composte IT e 14 EN. Peggiorate: nessuna.
- Tempo p95: IT 136 ms, EN 141 ms, contro 117-123 con `off` nella stessa macchina; limite 150. Sulle sole composte nuove è 152-155 ms.
- Con `off` nomi e ordine sono identici a prima, su tutti i 175 casi.
- Ancora incompleta nel corpus: `selection-agreement/compound:1` (per il "controllo" Kotlin esce il risolutore di build, non il revisore).

## Le 24 richieste nuove
Scritte prima di misurare, senza verbo iniziale, in ordine invertito o con congiunzioni diverse dal corpus. Prima esecuzione: 5 complete su 24; alla fine 19. **Non è una prova cieca**: hanno fatto emergere "sia ... sia", e i loro errori hanno orientato due correzioni (Go maiuscolo, parole del titolo). Restano incomplete:
- it 4 (Go: esce il risolutore di build), it 5 ("copertura" non è tradotta), it 10 e en 10 (la sicurezza eredita "Docker" e non trova l'agent di sicurezza);
- en 2 ("SQL": nessun candidato con prove).

## Corpi (PR09): contano i corpi, non le posizioni
In sessione si registra solo un corpo visibile per intero; il primo del messaggio anche se tagliato, perché ripeterlo non mostrerebbe di più. Un corpo già in sessione occupa ancora il suo posto.

| FSR_BODY_HITS / limite | corpi pertinenti | superflui | byte totali |
|---|---|---|---|
| prima di R04, 2 / 12000 | 20 | 44 | 400.008 |
| 0 / qualsiasi | 0 | 0 | 38.453 |
| 1 / 4000, 8000, 12000 | 32 | 9 | 180.443, 292.655, 304.612 |
| 2 / 4000 | 32 | 11 | 183.892 |
| 2 / 8000 | 32 | 12 | 302.731 |
| **2 / 12000 (predefinito)** | 33 | 18 | 343.844 |

Predefiniti invariati. Un solo corpo dimezza i superflui e ne perde uno pertinente, ma la prova è di un solo turno per richiesta: da riprendere con prove a più turni.
Con `off`, PR09 cambia i corpi in 4 casi: `02_confirm/cases:21`, `taxonomy:2`, `taxonomy:12` e nuova it 12 ricevono il secondo corpo che un agent in testa toglieva.

## Traguardo 80% e limiti
- Composte: corpus IT 95% (20/21), EN 100% (20/20); nuove IT 75% (9/12), EN 83% (10/12). Sulle nuove l'italiano è sotto il traguardo.
- Il corpus è sintetico, già consultato e con frasi ripetute: i numeri sono ottimistici. Il traguardo di release non è dimostrato.
- Al massimo due azioni. Un'installazione solo Codex non ha i moduli di codice: resta il comportamento di prima.
- La tassonomia (`scopes`) conserva la sua divisione per l'ambito tecnologia più attività, per non cambiare `off`.
