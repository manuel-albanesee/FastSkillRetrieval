# Learning e dati locali

Evento del client → caso in SQLite → revisione → giudizio offline. Codice in `src/fastskillretrieval/assets/fsr-learning.cjs`.

- `FSR_LEARNING_MODE` vale `collect` se assente. In questo modo prompt, contesto e risposte sono salvati in chiaro in `<FSR_HOME>/learning/reviews.sqlite3`. `off` disattiva la raccolta.
- `/fsr-learn-auto` e `/fsr-learn-manual` avviano profili creati da `learning_agents.py`.
- Le schede distillate stanno in `<progetto>/.fsr/distilled/` e servono all'indice distillato.
- I giudizi non cambiano il ranking.

**Invarianti.** Se l'archivio è occupato o negato, il recupero continua e l'utente riceve un avviso. Il valore predefinito e la verifica con stringa sentinella sono lavoro di R05.
