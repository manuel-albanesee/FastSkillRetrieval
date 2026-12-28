# Regole di accettazione

Soglie fissate dal piano prima dei benchmark. Non si abbassano dopo aver visto un risultato.

| Misura, per ciascuna lingua | Soglia | Campione finale |
|---|---:|---:|
| Singole, prima posizione | ≥75% | 150 su 200 |
| Singole, prime tre | ≥90% | 180 su 200 |
| Composte complete | ≥80% | 80 su 100 |
| Negativi con suggerimento | ≤5% | 10 su 200 |
| Latenza p95 per piattaforma | ≤150 ms | 1.000 richieste |
| Riduzione dell'input totale | limite inferiore 95% ≥20% | task appaiati, R06 |
| Successo dei task rispetto al nativo | non inferiorità, margine 2 punti | R07 |

- Intervallo che attraversa la soglia: esito incerto, serve una replica.
- Dato mancante: esito indeterminato, mai zero e mai astensione corretta.
- Contesto, utilizzo e costo sono tre misure separate. Nessuna sostituisce un'altra.
- Un risultato Claude non vale per Codex. Un risultato Linux non vale per Windows.
- Perdita di dati, contaminazione tra progetti o blocco del prompt impediscono il rilascio anche se preesistenti.
- Il replay da 151 casi è sviluppo e regressione, non prova finale.
