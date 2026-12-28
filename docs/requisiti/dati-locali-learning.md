---
id: req-20261228-dati-locali-learning
type: Requirement
description: I dati del learning si raccolgono solo su scelta, scadono, si cancellano e non fermano il recupero
status: attivo
revision: 1
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 8 PR 11
---

## Criteri
- AC-01: Senza FSR_LEARNING_MODE, o con off o un valore ignoto, non si creano learning/ né reviews.sqlite3 e nessun file conserva prompt, contesto o risposta.
- AC-02: Chi ha impostato FSR_LEARNING_MODE mantiene la scelta e l'aggiornamento non cancella i dati già raccolti.
- AC-03: Hook, banner, comandi fsr-learn-*, installer, README e guida dicono che la raccolta è facoltativa e spenta per impostazione predefinita.
- AC-04: FSR_MODE=suggest resta una scelta esplicita, scrive solo i termini di ricerca delle richieste senza risultati e il README lo dichiara.
- AC-05: Con raccolta attiva i casi scadono dopo FSR_LEARNING_DAYS (30, 0 = mai) e il loro testo, anche citato da casi recenti, non resta nei byte del file.
- AC-06: I casi raccolti prima della scadenza configurabile restano finché l'utente non imposta FSR_LEARNING_DAYS.
- AC-07: learning export produce solo id opachi, nomi delle risorse, conteggi e giudizi.
- AC-08: learning delete elimina casi e termini di ricerca, conserva l'indice e segnala un errore se non riesce.
- AC-09: Con archivio occupato, negato o non apribile e con sessioni parallele il recupero continua.

## Accettazioni
