---
id: req-20261228-runtime-node-verificato
type: Requirement
description: Un runtime Node senza FTS5 viene segnalato, non ignorato
status: attivo
revision: 1
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 4 PR 03, prova del 28 dicembre 2026 su Node 22.5-24
---

## Criteri
- AC-01: install restituisce un avviso con versione rilevata e minimo richiesto se node manca, non ha node:sqlite o non ha FTS5. L'installazione resta completa.
- AC-02: Con un runtime adatto install non aggiunge avvisi.
- AC-03: README, guida italiana e commento dell'hook indicano Node 22.16 o successivo della serie 22, oppure 24 o successivo.

## Accettazioni
