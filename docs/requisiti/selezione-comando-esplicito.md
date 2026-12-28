---
id: req-20261228-selezione-comando-esplicito
type: Requirement
description: Se la richiesta nomina un tipo di risorsa, il tipo giusto ha precedenza
status: attivo
revision: 2
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: plans/FSR-1.0/FSR-Piano-1.0-Caronte-ICM.md § 6 PR 05
---

## Criteri
- AC-01: Una richiesta operativa che chiede un solo tipo mostra al primo posto una risorsa di quel tipo, se ne esiste una sostenuta da tecnologia o azione.
- AC-02: Un tipo soltanto menzionato o citato, come in Explain the command output, lascia invariato l'ordine.
- AC-03: Il numero massimo di nomi mostrati e il limite di byte non aumentano.
- AC-04: Un indice senza la tabella dei tipi produce lo stesso risultato della versione precedente.
- AC-05: Una opzione ripristina la selezione precedente senza ricostruire l'indice.
- AC-06: Con un solo tipo chiesto, una risorsa di quel tipo sostenuta da tecnologia e azione, o il cui titolo nomina la tecnologia o l'azione, va al primo posto anche sotto la soglia di punteggio. Se la selezione è vuota compare solo quella.
- AC-07: Sotto la soglia non basta che il testo sostenga solo la tecnologia o solo l'azione, né un titolo su un'altra tecnologia.
- AC-08: La risorsa ammessa mostra nome e descrizione, mai il corpo, e resta soggetta al filtro d'intento.

## Accettazioni
