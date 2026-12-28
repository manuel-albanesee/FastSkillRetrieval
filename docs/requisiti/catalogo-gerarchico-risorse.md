---
id: req-20261228-catalogo-gerarchico-risorse
type: Requirement
description: Il catalogo a cartelle è sicuro, reversibile e misurato
status: attivo
revision: 2
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 6.1.4
---

## Criteri
- AC-01: Nessuna modifica ai plugin nativi. Con modalità off e shadow, stessi nomi e stesso contesto sui 151 casi a parità di configurazione R03.
- AC-02: Due omonimi di origine diversa restano distinti. Una risorsa con due riferimenti compare una volta. Nessun CONTEXT.md diventa strumento.
- AC-03: Rinominare una cartella o modificare il contratto padre invalida la firma. La ricostruzione a dati invariati mantiene l'ordine.
- AC-04: Riferimenti esterni, percorsi ambigui e conflitti sono diagnosticati. Nessun dato di un progetto entra nell'indice di un altro.
- AC-05: Go verbo e linguaggio, review e test, citazioni, due tecnologie, risorsa generica e plugin rimosso hanno un caso di controllo. Senza tabella si usa il percorso precedente.
- AC-06: In modalità riferimento il file risolto coincide con la sorgente installata. L'archivio proprio resta spento senza una prova nel client.
- AC-07: Ogni risorsa con un nome valido può avere una scheda. Senza una tecnologia del vocabolario sta nel segmento `general`, non ha il fatto `technology` e conta solo per un alias proprio; la tecnologia citata nella richiesta non la esclude. `inventory` e `sync` la propongono in `software/general/general/`; in coda restano solo i nomi non validi.

## Prove

Gestione e compilazione in `tests/test_directory_catalog.py`, recupero (PR05c) in `tests/directory-retrieval.test.cjs`. Misure in `docs/validation/r03b-catalogo.md`.

| Criterio | Prove | Resta aperto |
|---|---|---|
| AC-01 | `absent_catalog_leaves_the_index_as_before` (righe FTS e tabelle); `AC-01 off and shadow deliver the same bytes` | confronto sui 151 casi rifatto solo a mano (identici al 28/12) |
| AC-02 | `same_name_from_two_origins_stays_distinct`, `duplicate_ids_references_and_cycles`, `context_files_never_become_resources` | |
| AC-03 | `folder_rename_and_parent_contract_invalidate_the_index`, `digest_tracks_vocabulary_and_schema_versions`, `distilled_signature_follows_the_project_catalog` | |
| AC-04 | `bad_card_is_excluded_with_a_diagnosis`, `ambiguous_source_is_left_out`, `links_are_not_followed`, `project_catalog_is_compiled_only_into_an_index_of_that_project`, `shared_index_carries_no_catalog_of_a_project` | |
| AC-05 | `bad_card...` (`GO` rifiutato, sorgente rimossa), `sync_reports_changes_and_never_overwrites`, `no_resolved_card_means_no_table`; prove `AC-05 ...` del recupero (Go verbo, citazioni, negazioni, due tecnologie, tabella mancante o incoerente, risorsa rimossa) | |
| AC-06 | `card_compiles_path_contract_and_own_evidence` (chiave di staging della sorgente installata) | prova in un client reale; archivio proprio non implementato |
| AC-07 | `general_technology_compiles_without_a_technology_fact`, `compiled_card_is_selected_with_and_without_technology`, `inventory_proposes_and_queues`, `proposals_use_description_activity_and_queue_the_unsure`, `only_a_name_no_card_can_state_is_queued` | le schede generate da un modello non sono riviste da una persona |

## Accettazioni
