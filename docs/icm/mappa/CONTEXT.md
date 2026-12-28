# Mappa di sistema

Che cosa compone FSR, come si muovono i dati e che cosa si muove quando cambi qualcosa. Il codice resta la fonte. Verificata sulla revisione `a7e1d30` (0.4.2).

| Domanda | File |
|---|---|
| Cambio X, che cosa si rompe e quali test eseguo? | [impatto.md](impatto.md) |
| Che ruolo ha questo modulo e chi lo prova? | [inventario.md](inventario.md) |
| Come nasce l'indice? | [processi/indicizzazione.md](processi/indicizzazione.md) |
| Come si usa il catalogo a cartelle? | [processi/catalogo.md](processi/catalogo.md) |
| Come nasce un suggerimento? | [processi/recupero.md](processi/recupero.md) |
| Come si installa e si rimuove? | [processi/installazione.md](processi/installazione.md) |
| Che cosa viene conservato e come impara? | [processi/learning.md](processi/learning.md) |
| Che cosa espone il server MCP? | [processi/registro-mcp.md](processi/registro-mcp.md) |
| Come sarà fatto il catalogo a cartelle? | [catalogo-r03b.md](catalogo-r03b.md) |

## Parole che si confondono

- **kind**: nella tabella `capabilities` vale sempre `skill` per l'indice degli agenti. Il tipo vero (skill, agent, command) sta in `sources.json` e in `fsr_coding_facets`.
- **catalogo**: `catalog.py` è il vecchio archivio v1. L'indice usato dagli hook è il registro di `registry.py`.
- **indice**: quello di base è `<FSR_HOME>/index/<agente>`. Quello distillato è a generazioni, in `<progetto>/.fsr/experimental-index`.
- **strong**: decide se iniettare il testo completo. Non decide quali nomi mostrare.

Stati: **attivo** (percorso predefinito), **opzionale** (richiede un'opzione), **storico** (conservato per compatibilità), **esperimento** (non raggiunto dal prodotto).
