---
id: req-20261228-pubblicazione-atomica-indice
type: Requirement
description: L'indice base viene pubblicato per generazioni immutabili, senza combinazioni tra indice e sorgenti di build diverse
status: attivo
revision: 2
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 8 PR 10
---

## Criteri
- AC-01: Un lettore del puntatore prende indice, tag, definizioni e percorsi citati dalla stessa generazione, risolta una sola volta per evento, anche mentre un'altra viene pubblicata.
- AC-02: Un arresto, un errore o il disco pieno prima della sostituzione del puntatore lascia attiva la generazione precedente; il writer successivo rimuove i residui.
- AC-03: Si pubblica solo una generazione con integrity_check ok, righe abilitate presenti in sources.json e una definizione per ogni voce.
- AC-04: Un solo writer per home e client; il secondo attende un tempo limitato e fallisce con index_busy; il lock si libera se il processo muore.
- AC-05: index/<client> e sources/<client> restano popolati con una copia della generazione attiva; un errore sulla copia è riportato e riparato da init-index --if-stale.
- AC-06: Senza puntatore o con puntatore o generazione non validi i lettori usano i percorsi legacy.
- AC-07: rollback-index torna alla generazione precedente valida; la stessa richiesta riceve lo stesso corpo di prima.
- AC-08: La pulizia conserva la generazione attiva, la precedente e quelle ritirate da meno di 24 ore; un file bloccato rimanda la rimozione senza errori.
- AC-09: Un modello esaustivo con due writer e due reader non trova violazioni e trova un controesempio senza lock, grazia, validazione o risoluzione unica.
- AC-10: Con definizioni invariate, id e scope delle capacità sono uguali tra generazioni e --registry apre la copia in index/<client> con sources/<client>.
- AC-11: L'hook di Codex riceve fsr-index-profile.cjs e legge la generazione attiva; rimuovere un client non toglie l'asset che serve all'altro.
- AC-12: Registro, sources.json, index.json e definizioni di una generazione sono su disco (fsync) prima della sostituzione del puntatore.
- AC-13: La diagnostica del benchmark legge la stessa generazione usata dalla ricerca, anche se la copia legacy manca o è diversa.

## Accettazioni
