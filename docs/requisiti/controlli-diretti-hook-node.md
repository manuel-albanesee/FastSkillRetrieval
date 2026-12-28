---
id: req-20261228-controlli-diretti-hook-node
type: Requirement
description: Gli hook Node hanno prove dirette e copertura misurata
status: attivo
revision: 1
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 4 PR 02
---

## Criteri
- AC-01: search applica soglia assoluta, rapporto relativo, limite di posizioni e posti riservati agli agent, con un caso ammesso e uno escluso per ciascuna regola.
- AC-02: run restituisce null su indice assente, database corrotto, modo off e prompt non testuale, senza eccezioni.
- AC-03: renderHits rispetta il limite totale in byte e dichiara full, partial o absent secondo il testo visibile.
- AC-04: Il filtro d'intento sopprime le richieste solo testuali e lascia passare le stesse parole in una richiesta operativa.
- AC-05: La tassonomia non attiva l'ambito Go per il verbo inglese go e ripiega se il vocabolario dell'indice è diverso.
- AC-06: Un guasto introdotto in soppressione, soglia o budget fa fallire almeno un test.

## Accettazioni
