# {ID} - {lavoro in cinque parole}

Modello da copiare in `.icm/fsr-1-0/<run>/<fase>/CONTEXT.md`. Percorsi relativi alla radice del progetto.

## Inputs
- {file esatti, inclusi test, lockfile e script del verificatore}

## Process
1. Se un input manca, fermati e indicalo.
2. {trasformazione}
3. Criterio di arresto: {condizione osservabile}.

## Outputs
- {file modificabili} e `{fase}/output/handoff.md`

## Check
{comando deterministico che fallisce se il lavoro non è fatto}

## Rollback
{commit da annullare o opzione da spegnere, e prova del ritorno}
