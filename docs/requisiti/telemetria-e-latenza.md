---
id: req-20261228-telemetria-e-latenza
type: Requirement
description: Il risparmio di contesto e la latenza si misurano senza stime sostitutive e senza nascondere i guasti
status: attivo
revision: 2
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 9
---

## Criteri
- AC-01: L'input elaborato è input + cacheRead + cacheCreation per origine e modello. Output e costo restano separati e un'origine ignota resta tale.
- AC-02: I campioni cumulativi non si sommano. Delta, reset del contatore, duplicati e richieste tardive danno il totale corretto.
- AC-03: Un campo necessario mancante o non valido dà null con il motivo, mai zero.
- AC-04: result.usage, totali degli strumenti, prompt e identificativi dell'utente non entrano nel risultato.
- AC-05: Effetti appaiati e beneficio 1 - somma(L3)/somma(N) conservano il segno, con bootstrap per famiglia a seme fisso.
- AC-06: Una coppia con braccio, ripetizione o dato mancante è contata come non valida, non imputata, e lascia il verdetto indeterminato.
- AC-07: Il 20% è soddisfatto, per ogni lingua, solo con limite inferiore 95% >= 20% e successo non inferiore con margine di 2 punti.
- AC-08: Lo script legge esportazioni e osservazioni locali e stampa JSON senza avviare client.
- AC-09: La latenza va da prima dello spawn a stdout completo e uscita, con ID di sessione, serie multi-turno separata, p50/p95/p99, macchina e impronte, in una home temporanea.
- AC-10: Errori, timeout e uscite vuote impreviste sono contati e mai esclusi. Il run non è valido e non ha percentili.
- AC-11: Il lavoro si divide in blocchi senza spezzare sessioni. L'unione richiede stessa configurazione e tutti i campioni una sola volta.
- AC-12: Il profilo opzionale delle fasi gira in un processo separato e non cambia quello misurato.

## Accettazioni
