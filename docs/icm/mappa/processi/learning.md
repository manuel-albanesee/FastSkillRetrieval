# Learning e dati locali

Evento del client → caso in SQLite → revisione → giudizio offline. Codice in `src/fastskillretrieval/assets/fsr-learning.cjs`.

- `FSR_LEARNING_MODE` vale `off` se assente. `collect`, `auto` e `manual` salvano prompt, contesto e risposte in chiaro in `<FSR_HOME>/learning/reviews.sqlite3`. Ogni altro valore equivale a `off`, e la cartella non viene creata. Chi aveva impostato la variabile mantiene la scelta.
- A raccolta spenta, `/fsr-learn-auto` e `/fsr-learn-manual` rispondono che è disattivata. Il banner propone i due comandi solo a raccolta accesa.
- `prune` gira a ogni `UserPromptSubmit` con raccolta accesa: cancella i casi più vecchi di `FSR_LEARNING_DAYS` (30, `0` = mai), le righe collegate e il testo che casi più recenti citano in `previous`, poi esegue `VACUUM` (con `secure_delete` attivo). I casi senza il segno `retention`, raccolti prima, restano finché l'utente non imposta la variabile.
- `FSR_MODE=suggest` è indipendente: scrive in `<FSR_HOME>/suggestions.jsonl` i termini di ricerca delle richieste senza risultati, e nient'altro.
- La deduplica in `<FSR_HOME>/sessions/` contiene solo nomi di risorse e non è un dato di learning.
- `learning export` e `learning delete` (`learning_control.py`) sono comandi espliciti. L'esportazione non ha testo libero.
- `/fsr-learn-auto` e `/fsr-learn-manual` avviano profili creati da `learning_agents.py`.
- Le schede distillate stanno in `<progetto>/.fsr/distilled/` e servono all'indice distillato.
- I giudizi non cambiano il ranking da soli.

**Learning controllato** (`learning_control.py`, solo comandi espliciti).

1. `learning counts`: `proposed`, `shown`, `invoked`, `applied`, `judged_useful` per risorsa. `applied` è sempre `null`; `invoked` è `null` per i comandi; `shown` e `judged_useful` sono `null` senza un caso che li riporti.
2. `learning propose`: nuova versione di una scheda agent (ragione dai contatori, diff) in `<FSR_HOME>/proposals/claude.json`. La scheda non cambia.
3. `learning apply`: richiede `--report` e `--final-test`; rifiuta finestre sovrapposte, file di casi ripetuti o uguali al test finale e proposte superate. Scrive la scheda con `agent_review` e ricostruisce l'indice.
4. `learning rollback`: rimette la scheda precedente e ricostruisce l'indice.

**Limiti.** Solo schede degli agent. L'indice distillato non viene ricostruito. L'effetto della nuova scheda sulla qualità non è verificato dal codice.

**Invarianti.** Archivio occupato, negato o rotto: in ogni modalità il recupero continua e l'utente riceve un avviso. Verifica con stringa sentinella in `tests/test_learning_privacy.py`.
