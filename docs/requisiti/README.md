# Requisiti

Un file per comportamento. Il formato è quello di Caronte, verificato da `requirements.cjs status`.

- Front matter con `id`, `type`, `description`, `status`, `revision`, `validFrom`, `validTo`, `supersedes`, `sourceRef`.
- `## Criteri`, una riga per criterio: `- AC-01: testo`, massimo 300 caratteri.
- `## Accettazioni`, righe prodotte da `requirements.cjs accept`, mai scritte a mano.
- Cambiare il testo di un criterio richiede di aumentare `revision`. Un ID ritirato non si riusa.

`status` può essere verde con criteri mai accettati. Vanno contati a parte.

| Requisito | Fase |
|---|---|
| [controlli-diretti-hook-node.md](controlli-diretti-hook-node.md) | R01 |
| [rimozione-client-indipendente.md](rimozione-client-indipendente.md) | R01 |
| [integrazione-continua-piattaforme.md](integrazione-continua-piattaforme.md) | R01 |
| [runtime-node-verificato.md](runtime-node-verificato.md) | R01 |
| [protocollo-misura-release.md](protocollo-misura-release.md) | R02 |
| [selezione-comando-esplicito.md](selezione-comando-esplicito.md) | R03 |
| [catalogo-gerarchico-risorse.md](catalogo-gerarchico-risorse.md) | R03b |
| [richieste-composte.md](richieste-composte.md) | R04 |
| [pubblicazione-atomica-indice.md](pubblicazione-atomica-indice.md) | R05 |
| [dati-locali-learning.md](dati-locali-learning.md) | R05 |
| [learning-controllato.md](learning-controllato.md) | R05 |
| [telemetria-e-latenza.md](telemetria-e-latenza.md) | R06 |
| [isolamento-tra-progetti.md](isolamento-tra-progetti.md) | R07 |
