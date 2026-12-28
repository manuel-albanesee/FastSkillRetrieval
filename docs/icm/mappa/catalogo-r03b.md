# Progetto del catalogo a cartelle, R03b

Progetto senza implementazione. L'indice della baseline resta invariato in R00.

## Radici native e responsabilità

| Radice | Chi la mantiene | Nella fixture |
|---|---|---:|
| Plugin ECC, Vercel, Cloudflare | Gli autori dei plugin | sola lettura |
| `.claude/{skills,agents,commands}` del progetto | Il progetto | sola lettura |
| `~/.claude/...` | L'utente | sola lettura |
| `fsr-catalog/` | Il manutentore FSR | nuova, fuori dalle radici native |

La definizione originale resta la sola autorevole. Una scheda contiene riferimento, alias e identità. Il percorso `dominio/tecnologia/attività/tipo/` fornisce evidenza al ranking solo dopo la compilazione in SQLite. `CONTEXT.md` di cartella non diventa mai uno strumento.

## Decisioni

1. Compilazione dopo `stage` e prima della sostituzione dell'indice, in tabella `fsr_directory_facets`. `capability_fts` e i suoi pesi non cambiano.
2. Il vocabolario è quello esistente. Nessun secondo elenco di tecnologie.
3. La firma include percorsi normalizzati, digest di schede e contratti antenati, versioni di schema e vocabolario.
4. `FSR_DIRECTORY_MODE` parte da `off`. `shadow` non cambia la risposta.
5. Schede ambigue, orfane o in conflitto restano fuori dal ranking con una diagnosi.
6. Prima selezione: Go, Kotlin, Python e database. Le etichette si assegnano senza guardare le risposte attese dei benchmark.

Criteri in [catalogo-gerarchico-risorse.md](../../requisiti/catalogo-gerarchico-risorse.md).
