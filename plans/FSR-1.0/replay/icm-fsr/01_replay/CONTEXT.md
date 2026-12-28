# Riprodurre il comportamento della versione 0.4.2

## Input
Dal clone isolato al commit indicato nel piano, preparare i quattro cataloghi fissati. Usare il runner `../FSR-replay-v1.cjs` e la traccia `../../evidenze/replay-linux.json`. Il manifest elenca le dipendenze locali. Verificare anche la provenienza dell'indice prima del run.

## Processo
Il coordinatore controlla lo stato ed esegue il gate, poi dalla root genera un nuovo replay con --process come da piano. Niente credenziali o traffico verso modelli. Una sessione indipendente per caso. Lasciare intatto il riferimento.

## Output
`output/replay.json` generato sul posto in UTF-8. Nessuna modifica al prodotto.

## Check
Il verificatore `../check.cjs` confronta commit, numerosità, metriche, etichette, candidati mostrati e decisioni. Tempi e dimensioni dipendono dalla macchina. In caso di differenza fermarsi e classificare il primo scostamento. Il pass attesta solo riproducibilità.
