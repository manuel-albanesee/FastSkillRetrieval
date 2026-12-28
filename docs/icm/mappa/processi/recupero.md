# Recupero a ogni prompt

Prompt → candidati → filtro d'intento → contesto consegnato. Codice in `src/fastskillretrieval/assets/fsr-hook.cjs`, funzione `run`.

1. `indexProfile` sceglie indice di base o distillato (`FSR_DISTILLED_INDEX=1`).
1b. Ogni lettura passa da `openIndex`. Se l'indice ha `fsr_project_scope` e il percorso reale di `cwd` non è nel progetto registrato (assente o illeggibile vale come fuori), una vista temporanea `capabilities` copre la tabella: le risorse del progetto mancano da ricerca, tassonomia, tipo, clausole, catalogo, diagnostica, banner e distillazione, prima di ogni limite. Il percorso composto Python riceve l'elenco in `exclude`. Le statistiche BM25 restano quelle dell'intero indice. Verifica in `tests/test_project_isolation.py`.
2. `compoundHits` interviene solo con `FSR_COMPOUND_PYTHON` e `compound.sqlite3`. Altrimenti, anche per errore o timeout, restituisce null e prosegue il percorso lessicale.
3. Per Claude `fsr-coding-taxonomy.cjs` prova un ambito tecnologia più attività. Se non applicabile, si usa `search` sull'intero indice.
4. `search` filtra per soglia BM25 −12, rapporto 0,6 rispetto al primo, tre posizioni più due per gli agent.
5. Con ambito ambiguo e una sola tecnologia, `partialFallback` riordina e, nel modo `names`, impedisce i corpi.
5b. Con due azioni (`fsr-clauses.cjs`, `FSR_CLAUSE_MODE=apply`, predefinito) si sceglie una risorsa per clausola e la si mette ai primi posti (vedi sotto).
6. Solo Claude, con `FSR_DIRECTORY_MODE=apply|shadow` (predefinito `off`): `fsr-directory.cjs` riordina la selezione con le schede del [catalogo](catalogo.md) (vedi sotto).
7. `intentDecision` può sopprimere tutto, solo per Claude in modo `inject`.
8. `renderHits` scrive nomi, descrizioni degli agent e corpi forti, poi `capTotal` taglia al limite e solo allora si registrano in sessione i corpi visibili.

**Due azioni.** `split` divide la richiesta con la stessa `divide` usata da `compoundClauses`: due richieste, ciascuna con un tipo al singolare (o verbo, tecnologia e azione diversa), fuori dalle citazioni; mai per alternative, spiegazioni o plurali. Per ogni clausola `select` prende i primi 10 candidati del tipo senza tagli, tiene chi supera le soglie ordinarie o ha le prove di R03, ordina per prove tecnologia/azione, parole del titolo, BM25, nome. Con due scelte non restano alternative. Il corpo va solo a chi supera le soglie nella propria clausola. Una clausola negata non viene cercata. Il filtro d'intento guarda l'intera richiesta. `off` è il comportamento di prima, `shadow` scrive `clause_selection` nella cattura.

**Catalogo nel recupero.** Si legge solo `fsr_directory_facets`, per i soli candidati. Segnali: tecnologia, azione, tipo richiesto e alias come parole intere; nessuno se la richiesta non è operativa, contiene negazioni o alternative; il testo citato è mascherato. Contano in ordine tipo con tecnologia, tecnologia, azione; senza tecnologia o alias non conta nulla. Un `exclude` presente annulla la scheda. A parità resta l'ordine di prima; un primo risultato del tipo richiesto e sostenuto da nome o descrizione non si sposta. Chi sale non riceve il corpo. Con due azioni riconosciute dalla tassonomia, o sul percorso composto, il catalogo non interviene. Tabella assente, incoerente o errore: selezione precedente, con `reason` in `directory_catalog` della cattura. `shadow` consegna gli stessi byte di `off`. `FSR_DIRECTORY_EXTEND=1` è solo di laboratorio: fino a cinque candidati del ramo, entro cinque nomi.

**Invarianti.** Qualunque errore produce nessun output, mai un blocco del prompt. L'indice è aperto in sola lettura. Un corpo consegnato per intero compare al massimo una volta per sessione; uno tagliato o escluso dal limite totale si ripropone, salvo il primo del messaggio, che ha già avuto tutto lo spazio disponibile.

**Fuori dall'hook.** Chi legge `index/<agente>` direttamente (kit, CLI, hook 0.4.2 dopo un ritorno) vede tutto. Casi e dossier di learning sono per sessione: una sessione che passa dal progetto A a B conserva ciò che ha già visto in A. Un worktree fuori dalla radice vale come fuori; una cartella annidata, anche se è un altro repository, vale come dentro.

**Da sapere.** `sources.json` viene riletto per ogni candidato. In `bodies` il limite conta i corpi (scritti o già in sessione) in ordine di `bodySlot`, non le posizioni. `FSR_MODE=suggest` registra termini in `suggestions.jsonl` quando non trova nulla.
