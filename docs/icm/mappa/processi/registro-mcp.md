# Registro e server MCP

Pacchetti autorizzati → revisioni immutabili → strumenti MCP. Codice in `registry.py`, `server.py`, `contracts.py`, `capabilities.py`.

- L'indice degli hook è un registro come gli altri. Cambiare lo schema tocca entrambi.
- `server.py` espone le operazioni in modalità registro o catalogo v1.
- `migrations.py` converte v1 in v2 e protegge il backup in sola lettura. Se la protezione non è applicabile rifiuta con `backup_protection_unavailable`. È il comportamento osservato da root.

**Invarianti.** Lo stato appartiene a una sola radice. Un riferimento vecchio dà `stale_reference`, non contenuto diverso.

**Non toccare per il retrieval.** Il tipo operativo va in tabelle ausiliarie con prefisso `fsr_`, senza cambiare `capabilities.kind`.
