# Qualificare una versione

Una fase alla volta, dalla baseline alla candidatura. Il manifest di ogni run è locale, in `.icm/fsr-1-0/<run>/run.json`. Qui stanno le regole stabili.

| Fase | Dipende da | Esce con | Chi decide |
|---|---|---|---|
| R00 | nessuna | Mappa, contratti, replay 0.4.2 riprodotto | verificatore |
| R01 | R00 | Test Node diretti, matrice di rischio, CI | verificatore, CI |
| R02 | R00 | Protocollo v2 e verificatore del rapporto | verificatore, due revisori per le etichette |
| R03 | R01, R02 | Selezione per tipo | verificatore, set bloccato |
| R03b | R03 | Catalogo e confronto D0–D4 | verificatore, set bloccato |
| R04 | R03, R03b | Più azioni nella stessa richiesta | verificatore |
| R05 | R01 | Pubblicazione atomica, privacy | verificatore, Windows |
| R06 | R02, R03 | Telemetria e pilota | proprietario, per la spesa |
| R07 | R04–R06 | Verdetto per client e lingua | proprietario |

## Regole

- Modello di contratto in [fase-CONTEXT.md](fase-CONTEXT.md), soglie e regole in [accettazione.md](accettazione.md).
- I manifest si scrivono progressivamente, sul codice reale della fase.
- Il manifest del replay storico resta separato da quello di sviluppo.
- Ordine di lavoro: `icm.cjs status`, `gate`, piano, delega, revisione del diff, mutator light, suite, `check`, handoff.
- L'implementazione è affidata a subagent Sonnet 5.6 con effort medio. Il coordinatore progetta, rivede e verifica.
- Mutator light significa: solo le funzioni modificate, con i test mirati della fase. La passata completa di mutator, crapper e dryer su tutto il codice si fa una volta, dopo l'ultima fase.
- Push, merge, tag, release e spese esterne richiedono il proprietario.
