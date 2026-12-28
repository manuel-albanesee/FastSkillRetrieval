# Recupero a ogni prompt

Prompt → candidati → filtro d'intento → contesto consegnato. Codice in `src/fastskillretrieval/assets/fsr-hook.cjs`, funzione `run`.

1. `indexProfile` sceglie indice di base o distillato (`FSR_DISTILLED_INDEX=1`).
2. `compoundHits` interviene solo con `FSR_COMPOUND_PYTHON` e `compound.sqlite3`. Altrimenti restituisce null.
3. Per Claude `fsr-coding-taxonomy.cjs` prova un ambito tecnologia più attività. Se non applicabile, si usa `search` sull'intero indice.
4. `search` filtra per soglia BM25 −12, rapporto 0,6 rispetto al primo, tre posizioni più due per gli agent.
5. Con ambito ambiguo e una sola tecnologia, `partialFallback` riordina e, nel modo `names`, impedisce i corpi.
6. Solo Claude, con `FSR_DIRECTORY_MODE=apply|shadow` (predefinito `off`): `fsr-directory.cjs` riordina la selezione con le schede del [catalogo](catalogo.md) (vedi sotto).
7. `intentDecision` può sopprimere tutto, solo per Claude in modo `inject`.
8. `renderHits` scrive nomi, descrizioni degli agent e corpi forti, poi `capTotal` taglia al limite.

**Catalogo nel recupero.** Si legge solo `fsr_directory_facets`, per i soli candidati. Segnali: tecnologia, azione, tipo richiesto e alias come parole intere; nessuno se la richiesta non è operativa, contiene negazioni o alternative; il testo citato è mascherato. Contano in ordine tipo con tecnologia, tecnologia, azione; senza tecnologia o alias non conta nulla. Un `exclude` presente annulla la scheda. A parità resta l'ordine di prima; un primo risultato del tipo richiesto e sostenuto da nome o descrizione non si sposta. Chi sale non riceve il corpo. Con due azioni riconosciute dalla tassonomia, o sul percorso composto, il catalogo non interviene. Tabella assente, incoerente o errore: selezione precedente, con `reason` in `directory_catalog` della cattura. `shadow` consegna gli stessi byte di `off`. `FSR_DIRECTORY_EXTEND=1` è solo di laboratorio: fino a cinque candidati del ramo, entro cinque nomi.

**Invarianti.** Qualunque errore produce nessun output, mai un blocco del prompt. L'indice è aperto in sola lettura. Un corpo compare al massimo una volta per sessione.

**Da sapere.** `sources.json` viene riletto per ogni candidato. In `bodies` il limite usa la posizione globale, quindi un agent in testa consuma un posto. `FSR_MODE=suggest` registra termini in `suggestions.jsonl` quando non trova nulla.
