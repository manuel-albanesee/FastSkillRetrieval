---
id: req-20261228-integrazione-continua-piattaforme
type: Requirement
description: Ogni modifica è provata su Linux e Windows alle versioni dichiarate
status: attivo
revision: 2
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 4 PR 03
---

## Criteri
- AC-01: Il flusso prova Python 3.13 con Node 22.16 e Node 24 su Linux e Windows, e verifica node:sqlite e FTS5 prima dei test.
- AC-02: Uno skip non previsto o una raccolta vuota fanno fallire il flusso. MAX_PATH è eseguito su Windows.
- AC-03: Ruff blocca i rilievi nuovi e conserva quelli esistenti in una baseline con impronta.
- AC-04: Wheel e sdist contengono tutti gli asset e l'installazione funziona fuori dalla radice con PYTHONPATH disattivato.
- AC-05: Il flusso ha permessi di sola lettura e non pubblica né modifica il repository.

## Accettazioni
