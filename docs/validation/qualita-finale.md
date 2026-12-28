# Qualità finale della candidata 1.0

28 dicembre 2026, ramo `claude/project-thread-thjl7y`, commit `c845212`, [PR 12](https://github.com/manuel-albanesee/FastSkillRetrieval/pull/12) in bozza. Nessun merge, tag, release o spesa.

## Verdetto

**La candidata non è accettabile come 1.0 finché le voci aperte non sono chiuse.**

| Client e lingua | Verdetto | Motivo | Evidenze |
|---|---|---|---|
| Claude Code, italiano | sotto soglia | singole 26/37 (70,3%) sul corpus di sviluppo, contro ≥75% in prima posizione e ≥90% nelle prime tre | [R03](r03-richieste-singole.md), [R07](r07-stato.md) |
| Claude Code, inglese | sopra soglia sullo sviluppo, non provato sul cieco | singole 22/23 e composte 20/20, su casi già consultati | [R04](r04-richieste-composte.md), [R07](r07-stato.md) |
| Codex, italiano | non misurato | solo compatibilità in cartelle temporanee e risposta MCP | [R07](r07-stato.md) |
| Codex, inglese | non misurato | solo compatibilità in cartelle temporanee e risposta MCP | [R07](r07-stato.md) |

Le soglie sono quelle di [accettazione.md](../icm/release/accettazione.md).

## Recupero

I 151 casi di sviluppo erano già stati consultati, quindi i numeri sono solo descrittivi. Il codice finale non ha dato errori. I valori della 0.4.2 sulle composte coincidono con la base di [R03](r03-richieste-singole.md).

| Misura | IT finale | IT 0.4.2 | EN finale | EN 0.4.2 |
|---|---|---|---|---|
| Singole, prima posizione | 26/37 | 15/37 | 22/23 | 17/23 |
| Singole, prime tre | 26/37 | non riportato | 22/23 | non riportato |
| Composte complete | 20/21 | 4/21 | 20/20 | 6/20 |
| Negativi con suggerimento | 1/28 | non riportato | 1/22 | non riportato |

Sulle 24 richieste composte nuove di [R04](r04-richieste-composte.md) il risultato è 9/12 in italiano (sotto l'80%) e 10/12 in inglese.

Il catalogo a copertura completa (590 schede) non migliora con nessuna variante, e in inglese la prima posizione scende da 22 a 20 su 23. Resta spento ([R03b](r03b-catalogo.md)).

## Verifiche

- **CI** su `c845212`: tutto verde su Ubuntu e Windows, Node 22.16.0 e 24, installazione base e quality ([PR 12](https://github.com/manuel-albanesee/FastSkillRetrieval/pull/12), [workflow](../../.github/workflows/ci.yml)).
- **Suite locale Linux:** 946 test Python passati e 1 saltato (solo Windows), 123 test Node.
- **Analisi statica e copertura:** ruff gate con 0 segnalazioni nuove (290 contro una baseline di 305), copertura 85%.
- **ICM:** le 9 fasi R00–R07, con R03b, hanno una ricevuta `pass` valida. Le ricevute restano locali.

## Latenza dell'hook

Runner CI condivisi, 4 CPU, Node 24, 590 risorse, 1.000 richieste per serie, 0 errori. Il limite è 150 ms sul p95. Non sono macchine di un utente.

| Sistema | Serie | p50 | p95 | p99 |
|---|---|---|---|---|
| Linux | singole | 40 ms | 58 ms | 64 ms |
| Linux | multi-turno | 40 ms | 58 ms | 64 ms |
| Windows | singole | 56 ms | 79 ms | 120 ms |
| Windows | multi-turno | 53 ms | 69 ms | 78 ms |

Il confronto con la base precedente è in [R06](r06-latenza.md).

## Qualità del codice

Questi risultati vengono da log locali, non archiviati nel repository.

**Crapper.** Su 924 funzioni, 138 hanno CRAP ≥10. Di queste, 137 erano già nella 0.4.2 e una è nuova: `parseArgs` di `release_eval` (complessità 9, copertura 75%, CRAP 10,3). Le funzioni nuove o cresciute erano state riportate sotto la soglia di complessità prima della misura. La copertura degli script lanciati come sottoprocesso non è contata.

**Dryer.** Ci sono 6 coppie duplicate, tutte preesistenti: `benchmark_ingestion`/`benchmark_registry`, due in `e5_rrf_proto`/`judge_eval`, due funzioni di `host_bridge`, `measure_claude_catalog`/`evaluation` e `catalog`/`registry`. Sono motivate perché si tratta di script autonomi o di concetti distinti. Il dryer non analizza i `.cjs`; su copie `.ts` trova una coppia `projectRoot` (`fsr-distillation`/`fsr-index-profile`), lasciata perché gli asset si installano separatamente.

**Mutator.** Su tutto il codice, in due passaggi (prima pochi test rapidi per riga, poi tutti i pertinenti sui superstiti): 3.723 mutanti uccisi, 1.468 sopravvissuti e 403 non coperti, cioè il 71,7% sui coperti. La misura precede gli ultimi 29 test sulle parti rischiose, che uccidono fino a 64 di quei sopravvissuti (alcuni potevano già essere uccisi da pytest). Il catalogo è stato rimisurato dopo la modifica finale. Gli script senza test propri e il mod TypeScript non sono misurati; per gli script lanciati come sottoprocesso la copertura è parziale.

**Parti rischiose della 1.0** (isolamento, learning, indice, hook). I 105 mutanti su righe nuove sono stati classificati: 64 uccisi da test nuovi, 13 già uccisi e 28 equivalenti. Gli altri superstiti sono debito aperto: è una scelta del coordinatore, che il proprietario può estendere.

## Voci aperte

Servono il proprietario:

1. set cieco, con prompt autorizzati e due revisori;
2. sessioni reali di Claude e Codex;
3. pilota con telemetria (spesa e OpenTelemetry Collector), da cui dipendono la riduzione del 20% e la non inferiorità;
4. decisione firmata;
5. dopo l'accettazione: promozione, tag e PR in Caronte ([procedura](../icm/release/promozione.md)).

Restano inoltre questi limiti:

- L'italiano è sotto il 75% sulle singole già sul corpus di sviluppo (70,3%).
- Un'installazione solo Codex non ha la scelta per tipo né quella per due azioni.
- L'autocompact a 200k richiesto per i subagent non risulta confermato attivo: il profilo di agente dedicato non era disponibile.

## Appendice: i 15 file con più superstiti

Stessa misura del mutator descritta sopra, precedente agli ultimi 29 test.

| File | Uccisi | Sopravvissuti | Non coperti |
|---|---:|---:|---:|
| `src/fastskillretrieval/assets/fsr-hook.cjs` | 300 | 159 | 6 |
| `src/fastskillretrieval/registry.py` | 257 | 149 | 30 |
| `src/fastskillretrieval/host_bridge.py` | 106 | 65 | 11 |
| `src/fastskillretrieval/experiment.py` | 50 | 64 | 46 |
| `src/fastskillretrieval/assets/fsr-distillation.cjs` | 56 | 59 | 0 |
| `src/fastskillretrieval/assets/fsr-learning.cjs` | 146 | 58 | 4 |
| `src/fastskillretrieval/evaluation.py` | 94 | 55 | 9 |
| `src/fastskillretrieval/catalog.py` | 75 | 54 | 8 |
| `src/fastskillretrieval/graph.py` | 78 | 52 | 2 |
| `src/fastskillretrieval/capabilities.py` | 96 | 49 | 6 |
| `src/fastskillretrieval/assets/fsr-coding-taxonomy.cjs` | 102 | 43 | 0 |
| `scripts/benchmark_skill_graph.py` | 51 | 42 | 15 |
| `scripts/benchmark_ingestion.py` | 49 | 36 | 5 |
| `src/fastskillretrieval/migrations.py` | 88 | 33 | 3 |
| `src/fastskillretrieval/agent_index.py` | 112 | 31 | 20 |
