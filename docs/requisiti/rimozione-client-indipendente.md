---
id: req-20261228-rimozione-client-indipendente
type: Requirement
description: Rimuovere un client non danneggia l'altro
status: attivo
revision: 1
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 4 e § 10
---

## Criteri
- AC-01: Con Claude e Codex installati, la rimozione di Codex conserva la mod fsr-agent-listing e la voce CLAUDE_CODE_PLUGIN_DIRS di Claude.
- AC-02: La rimozione di Claude elimina la mod e la sua voce, e conserva hook e impostazioni di Codex.
- AC-03: Installazione e rimozione ripetute non cambiano le voci altrui nei file di impostazioni.

## Accettazioni
