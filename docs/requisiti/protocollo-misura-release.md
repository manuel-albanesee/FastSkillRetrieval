---
id: req-20261228-protocollo-misura-release
type: Requirement
description: Un rapporto di qualità è completo, ricalcolabile e non premia i guasti
status: attivo
revision: 1
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 5
---

## Criteri
- AC-01: Il verificatore ricalcola ogni metrica dalle righe e dai casi e respinge un rapporto con riepilogo, riga o impronta alterati.
- AC-02: Caso mancante, duplicato, in errore o scaduto rende il run non valido. Non vale mai come astensione corretta.
- AC-03: Una composta è completa solo se ogni gruppo è coperto da una risorsa visibile diversa, salvo annotazione esplicita.
- AC-04: Le soglie valgono per ciascuna lingua. Una lingua assente o un campione sotto il minimo dà esito indeterminato, non superato.
- AC-05: Il rapporto riporta intervalli di Wilson al 95% e, tra due bracci, un intervallo bootstrap appaiato per famiglia con seme fisso.
- AC-06: Famiglie in più partizioni, prompt duplicati o un set cieco già consultato sono respinti prima del run.
- AC-07: Contano solo i nomi visibili nel testo consegnato. Un corpo tagliato o un agent solo descritto è registrato come tale.

## Accettazioni
