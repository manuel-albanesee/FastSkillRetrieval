# Indice d'impatto

Prima riga utile per chi modifica: trova l'elemento, controlla che cosa si muove, esegui i test mirati.

| Se cambi | Si muove | Non si muove | Test mirati |
|---|---|---|---|
| Tassonomia: `fsr-coding-vocabulary.json`, `coding_taxonomy.py`, `fsr-coding-taxonomy.cjs` | Digest del vocabolario, firma dell'indice, faccette da ricostruire, ambito di `compound` | Indice Codex, registro MCP | `tests/test_coding_taxonomy.py`, `tests/coding-taxonomy.test.cjs`, `tests/test_agent_index.py` |
| `agent_index.stage` o i prefissi `agent--`, `cmd--` | `sources.json`, `describe`, `AGENT_SLOTS`, faccette, `compound.build`, etichette dei replay, Caronte | Schema del registro | `tests/test_agent_index.py`, `tests/test_prompt_hook.py`, `tests/test_distilled_index.py` |
| `_candidate`, `focus`, `agent_quality.py` | Testo indicizzato, punteggi BM25, `QUALITY_VERSION` | Consegna dei corpi | `tests/test_agent_index.py`, `tests/test_agent_quality.py`, replay |
| `signature` o `init_index` | `--if-stale`, avvio di Caronte, indice distillato | Selezione a indice fermo | `tests/test_agent_index.py`, `tests/test_distilled_index.py` |
| `search`, soglie `LIMITS`, `EXPAND` | Tutti i candidati, tassonomia, fallback, composte | Filtro d'intento | `tests/test_prompt_hook.py`, `tests/test_hook_eval.py`, `tests/fsr-hook.test.cjs`, replay |
| `strong`, `bodies`, `renderHits`, `capTotal` | Testo consegnato, deduplica di sessione, costo | Ordine dei candidati | `tests/test_prompt_hook.py`, `tests/fsr-hook.test.cjs` |
| `fsr-intent.cjs` o il modello | Falsi positivi, sicurezza dell'ambito in tassonomia | Punteggi BM25 | `tests/test_prompt_hook.py`, `tests/fsr-intent.test.cjs`, `tests/test_gate_eval.py` |
| `compound.py`, `compoundClauses` | Richieste a due azioni con E5 installato | Percorso lessicale predefinito | `tests/test_coding_taxonomy.py`, `tests/test_distilled_index.py` |
| `install_agent.py`, `learning_agents.py` | Impostazioni dell'utente, asset copiati, mod | Indice | `tests/test_agent_index.py`, `tests/test_candidate_shadow.py` |
| Nuovo asset in `assets/` | `CLAUDE_HOOK_ASSETS`, `package-data` in `pyproject.toml`, wheel, `MANIFEST.in` | sdist dei soli `.py` | `tests/test_agent_index.py`, build |
| `fsr-learning.cjs` | `reviews.sqlite3`, privacy, latenza | Risultati a learning spento | `tests/test_prompt_hook.py`, `tests/test_candidate_shadow.py` |
| `registry.py`, `server.py`, `contracts.py` | Contratto MCP, migrazioni, indice degli hook, schemi | Testo degli hook | `tests/test_registry*.py`, `tests/test_interfaces.py`, `tests/test_json_schemas.py` |
| `migrations.py` | Passaggio da v1 a v2, backup | Indici degli agenti | `tests/test_registry_migrations.py`, come utente non root |

Una modifica che dichiara di non cambiare la selezione deve anche ripetere il confronto della [baseline](../../validation/r00-baseline.md).
