# Indicizzazione

Definizioni installate → generazione privata (copie e registro SQLite) → validazione → sostituzione del puntatore → copia sui percorsi legacy. Codice in `src/fastskillretrieval/agent_index.py` e `index_generations.py`.

1. `collect_claude` e `collect_codex` elencano utente, progetto e plugin. `_skills` guarda solo i figli diretti con `SKILL.md`. `_files` scende ricorsivamente e unisce le cartelle con `:`, quindi un Markdown estraneo sotto `agents/` diventa un agent.
2. `writer_lock` ammette un writer per home e client (transazione esclusiva su `g/<agente>/writer.lock`, attesa massima 600 s) e rimuove i residui di writer interrotti.
3. `signature` riassume tipo, nome, origine, data e dimensione. Con `--if-stale` una firma uguale a quella della generazione attiva evita la ricostruzione e ripara la copia legacy. Gli allegati di una skill non contano. Senza generazione attiva si ricostruisce.
4. `stage` copia in `g/<agente>/<12 hex>/sources/<agente>`. Le collisioni ricevono suffisso d'origine, poi numerico.
5. `build_registry` scopre, invia e pubblica nello stesso albero, in `index/<agente>`. Una definizione non valida finisce in `skipped`; su Windows anche quella che supererebbe i 259 caratteri di percorso (`path_too_long`).
6. `coding_taxonomy.index_facets` aggiunge le faccette, solo per Claude.
6b. `project_only` confronta la raccolta con e senza progetto: la differenza (risorse del progetto, plugin locali o abilitati solo lì, anche per effetto di un plugin utente disabilitato) è marcata `project_only` in `sources.json` e scritta, con il percorso reale del progetto, nella tabella `fsr_project_scope`. Versione, radice e marcate entrano nella firma. Senza marcate la tabella non c'è.
7. `publish` valida (`integrity_check`, righe abilitate in `sources.json`, una definizione per voce), poi scrive su disco con `fsync` i file della generazione (su ext4 0,14 s per 6000 definizioni; su NTFS non misurato) e solo allora sostituisce `current.json` (file temporaneo, fsync, `os.replace`). Il puntatore porta generazione attiva, precedente e date di ritiro.
8. `mirror` copia la generazione attiva su `sources/<agente>` e `index/<agente>`. Un errore compare come `mirror_error` e non annulla la pubblicazione.

Stati: staging → validated → active → retired → rimossa. La pulizia conserva attiva, precedente e ritirate da meno di 24 ore. `rollback-index` riporta il puntatore alla precedente valida e aggiorna la copia; il successivo `init-index --if-stale` ricostruisce se le definizioni installate differiscono da quella generazione.

**Lettori.** Hook, distillazione, `review-agents` e la costruzione dell'indice composto risolvono il puntatore una volta e prendono tutto da lì. Puntatore o generazione non validi: percorsi legacy. L'hook usa `resolveGeneration` di `fsr-index-profile.cjs`, installato con entrambi i client e rimosso solo quando non ne resta nessuno.

**Invarianti.** Gli originali sono solo letti. Una definizione errata non ferma l'indice. L'indice Codex non ha faccette. Una generazione pubblicata non viene riscritta, salvo l'aggiunta di `compound.sqlite3`. Verifica in `tests/test_index_generations.py` e nel modello `tests/test_generation_model.py`.

**Un indice per client.** `init-index` in un altro progetto sostituisce il precedente. Un plugin utente disabilitato dal progetto indicizzato manca dall'indice anche altrove, fino alla successiva ricostruzione. Per indici separati si usa un `FSR_HOME` per progetto.

**Limiti noti.** La garanzia vale solo per chi segue il puntatore: chi legge `index/<agente>` e `sources/<agente>` (per esempio il kit Caronte) può ancora osservare la breve sostituzione delle due cartelle. La radice registrata in `registry.sqlite3`, lo scope e gli id delle capacità derivano dal percorso stabile `sources/<agente>` (`identity_root` di `Registry`), quindi non cambiano tra generazioni. L'indice distillato pubblica con un puntatore proprio (`experimental-index/current.json`) in `g/<12 hex>`; legge ancora le generazioni `generations/<32 hex>` della 0.4.2.
