# Prove e verdetti

Rapporti depurati. Le ricevute e i log restano locali in `.icm/`.

| Rapporto | Stato |
|---|---|
| [R00, baseline 0.4.2](r00-baseline.md) | riprodotta |
| [R02, protocollo v2](r02-protocollo.md) | decisioni fissate, set cieco assente |
| [R03, richieste singole](r03-richieste-singole.md) | leve A e B adottate, parole nuove scartate |
| [R03b, catalogo a cartelle](r03b-catalogo.md) | resta spento |
| [R04, richieste con due azioni](r04-richieste-composte.md) | adottata, predefinito `apply` |
| [R06, latenza dell'hook](r06-latenza.md) | p95 locale -26%; riferimento Linux p95 80 ms; in CI su `c845212` p95 singole/multi-turno: Windows 79/69 ms, Linux 58/58 ms ([qualità finale](qualita-finale.md)) |
| [R07, stato dell'accettazione](r07-stato.md) | release non accettata |
