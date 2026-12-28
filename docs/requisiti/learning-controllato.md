---
id: req-20261228-learning-controllato
type: Requirement
description: Le modifiche suggerite dal learning sono esplicite, versionate, provate su dati separati e reversibili
status: attivo
revision: 1
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 8 PR 12
---

## Criteri
- AC-01: learning counts distingue proposed, shown, invoked, applied e judged_useful per risorsa e usa null quando l'host non espone il dato.
- AC-02: Una bassa frequenza non disattiva e non rimuove mai una risorsa.
- AC-03: learning propose salva sotto FSR_HOME una versione numerata con ragione e diff, senza testo dei prompt, e non cambia la scheda né l'indice.
- AC-04: Solo learning apply esplicito cambia la scheda con agent_review e ricostruisce l'indice; se la ricostruzione fallisce la scheda resta com'era.
- AC-05: learning rollback ripristina la versione precedente e ricostruisce l'indice; non sovrascrive una scheda cambiata nel frattempo.
- AC-06: apply richiede un rapporto con sviluppo e periodo successivo disgiunti, con file di casi diversi.
- AC-07: apply rifiuta un rapporto che usa il file di casi dichiarato come test finale, anche se copiato con altro nome.
- AC-08: Una proposta superata da una modifica della scheda o della definizione non si applica.

## Accettazioni
