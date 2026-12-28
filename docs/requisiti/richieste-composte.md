---
id: req-20261228-richieste-composte
type: Requirement
description: Una richiesta con due azioni mostra una risorsa adatta per ciascuna
status: attivo
revision: 1
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 7 PR 06, 07, 09
---

## Criteri
- AC-01: Due richieste, ciascuna con un tipo di risorsa al singolare, o ciascuna con verbo, tecnologia e azione diversa, sono due clausole, anche senza verbo iniziale o in ordine invertito. Massimo due.
- AC-02: La clausola senza una tecnologia propria prende quelle della frase; se ne ha una propria usa solo quella.
- AC-03: Non si divide un'azione sola con due tecnologie, un'alternativa (A oppure B), la spiegazione di una risorsa, un elenco al plurale o un testo citato: resta il comportamento singolo.
- AC-04: La clausola negata è esclusa dalla ricerca; le citazioni restano intere.
- AC-05: Il percorso Python facoltativo conserva contratto e comportamento e usa la stessa funzione di divisione.
- AC-06: Ogni clausola ha candidati propri (i primi 10, prima delle soglie globali) del tipo chiesto; il primo eleggibile di ciascuna va ai primi posti, la stessa risorsa o una sua variante una sola volta.
- AC-07: Se tutte e due le azioni hanno un candidato non si aggiungono alternative; se una sola lo ha, segue il resto della selezione entro lo stesso numero di nomi. Indice senza tabella dei tipi: comportamento di prima.
- AC-08: FSR_CLAUSE_MODE=off dà il risultato di prima; shadow registra solo la differenza; apply è il predefinito. Il filtro d'intento resta sull'intera richiesta.
- AC-09: Una risorsa portata solo dalla via a clausole riceve il corpo solo se supera le soglie ordinarie nella ricerca della sua clausola.
- AC-10: FSR_BODY_HITS limita i corpi, scritti ora o già consegnati nella sessione, non le posizioni: un agent o un risultato senza corpo non ne consuma. Le scelte delle clausole hanno la precedenza.
- AC-11: In sessione si registra solo un corpo presente per intero nel testo finale; il primo del messaggio anche se tagliato dal limite totale. Un corpo assente si ripropone.

## Accettazioni
