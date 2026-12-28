# Inventario dei moduli

Test indicati per nome senza `tests/test_` e `.py`. Copertura dei rami misurata il 28 dicembre 2026, Linux.

## Recupero negli agenti

| Modulo in `src/fastskillretrieval/` | Stato | Responsabilità | Test | Copertura |
|---|---|---|---|---:|
| `agent_index.py` | attivo | Scoperta, staging, metadati, firma, pubblicazione | agent_index, agent_review, agent_quality | 84% |
| `agent_quality.py` | attivo | Correzioni e alias dei subagent | agent_quality | 99% |
| `agent_review.py` | opzionale | Revisione manuale di nomi e descrizioni | agent_review | 94% |
| `coding_taxonomy.py` | attivo | Faccette tecnologia e attività | coding_taxonomy | 100% |
| `distilled_index.py` | opzionale | Indice a generazioni con schede distillate | distilled_index | 86% |
| `compound.py` | opzionale | Selezione BM25 più E5 per due azioni | coding_taxonomy, distilled_index | 72% |
| `install_agent.py` | attivo | Hook, comandi, impostazioni del client | agent_index, agent_review, candidate_shadow | 91% |
| `learning_agents.py` | attivo | Profili e comandi di learning | candidate_shadow, prompt_hook | 79% |
| `hide_agents.py`, `hide_skills.py` | opzionale | Nascondono risorse native, con ripristino | hide_agents, hide_skills | 92%, 95% |
| `console_ui.py`, `cli.py` | attivo | Riga di comando | agent_review, capability_interfaces, experiment_cli | 83%, 31% |

| Asset Node in `assets/` | Stato | Responsabilità | Test |
|---|---|---|---|
| `fsr-hook.cjs` | attivo | Ricerca, filtro, consegna del contesto | prompt_hook, hook_eval |
| `fsr-coding-taxonomy.cjs` | attivo | Ambito per tecnologia e attività | coding_taxonomy |
| `fsr-intent.cjs` | attivo | Decide se tacere | prompt_hook |
| `fsr-learning.cjs` | attivo | Raccolta dei casi in SQLite | prompt_hook, candidate_shadow |
| `fsr-distillation.cjs` | opzionale | Schede sintetiche | prompt_hook |
| `fsr-index-profile.cjs` | opzionale | Risoluzione della generazione | distilled_index, candidate_shadow |
| `fsr-candidate-shadow.cjs` | opzionale | Previsione senza effetti | candidate_shadow |
| `fsr-agent-listing/` | attivo | Accorcia l'elenco dei subagent | `register.test.ts`, solo nell'host |

I test Python avviano Node come processo. La copertura V8 dei CJS è zero finché R01 non aggiunge prove dirette.

## Registro e MCP

| Modulo | Stato | Test | Copertura |
|---|---|---|---:|
| `registry.py`, `capabilities.py`, `contracts.py`, `packages.py` | attivo | registry e derivati, capability_contracts, planner | 86%, 80%, 94%, 85% |
| `graph.py` | attivo | skill_graph, incremental_graph | 94% |
| `server.py` | attivo | interfaces, tramite processo separato | 0% misurato |
| `runtime.py` | attivo | runtime_bindings | 79% |
| `migrations.py`, `catalog.py`, `legacy.py` | storico | registry_migrations, catalog | 77%, 86%, 88% |
| `skill_syntax.py` | attivo | skill_syntax | 99% |

## Misura ed esperimenti

`evaluation.py`, `experiment.py`, `experiment_cli.py`, `experiment_runner.py`, `retrieval_evaluation.py`, `client_profiles.py`, `client_observations.py`, `claude_context.py`, `native_integration.py`, `host_bridge.py`. Stato **esperimento** o operatore. Nessun hook li importa.

## Consumatori esterni noti

Caronte legge direttamente `index/claude/registry.sqlite3` e `sources.json` (`skill-suggest.cjs`), importa `agent_index` e `install_agent` per verificare l'installazione (`fsr-setup.cjs`), esegue `init-index --if-stale` (`fsr-index.cjs`) e avvia `serve` (`fsr-mcp.cjs`). Percorsi, nomi di tabella e chiavi di `sources.json` sono quindi un'interfaccia pubblica.
