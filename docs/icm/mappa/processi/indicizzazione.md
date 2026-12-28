# Indicizzazione

Definizioni installate → copie di staging → registro SQLite → sostituzione dell'indice attivo. Codice in `src/fastskillretrieval/agent_index.py`.

1. `collect_claude` e `collect_codex` elencano utente, progetto e plugin. `_skills` guarda solo i figli diretti con `SKILL.md`. `_files` scende ricorsivamente e unisce le cartelle con `:`, quindi un Markdown estraneo sotto `agents/` diventa un agent.
2. `signature` riassume tipo, nome, origine, data e dimensione. Con `--if-stale` una firma uguale evita la ricostruzione. Gli allegati di una skill non contano.
3. `stage` cancella e ricrea `sources/<agente>`. Le collisioni ricevono suffisso d'origine, poi numerico.
4. `build_registry` scopre, invia e pubblica. Una definizione non valida finisce in `skipped`.
5. `coding_taxonomy.index_facets` aggiunge le faccette, solo per Claude.
6. `init_index` scrive in `index/<agente>.building`, elimina l'indice attivo e rinomina.

**Invarianti.** Gli originali sono solo letti. Una definizione errata non ferma l'indice. L'indice Codex non ha faccette.

**Punti deboli noti.** Tra i passi 3 e 6 i lettori vedono sorgenti nuove con indice vecchio, e per un istante nessun indice. Nessun blocco tra due scrittori. Previsto in R05. L'indice distillato pubblica già tramite puntatore (`distilled_index.update_pointer`).
