---
id: req-20261228-catalogo-gerarchico-risorse
type: Requirement
description: Il catalogo a cartelle è sicuro, reversibile e misurato
status: attivo
revision: 1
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

## Accettazioni
