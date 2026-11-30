# Registro esperimenti di retrieval italiano

Ultimo aggiornamento: 2026-11-30 (esperimenti eseguiti a novembre 2026).

## 1. Scopo e metriche

Capire se si può migliorare il suggerimento di skill/agent per prompt in italiano. L'hook `src/fastskillretrieval/assets/fsr-hook.cjs` usa FTS5 bm25 con pesi `0,5,4,4,3,2` e un'espansione IT->EN a dizionario (EXPAND). Il catalogo ha 569 strumenti; la colonna `technologies` è vuota per tutti.

| Metrica | Significato |
|---|---|
| named | positivi in cui lo strumento atteso è nominato |
| R@1, R@3 | l'atteso è primo / tra i primi 3 |
| MRR | mean reciprocal rank sui positivi |
| noise | nomi non attesi suggeriti |
| negNamed | negativi con almeno un nome suggerito (più basso è meglio) |

## 2. Set di dati

| Set | File | Split | Casi | Positivi | Negativi |
|---|---|---|---|---|---|
| dev | `scripts/hook_eval_cases_it.json` | dev | 40 | 19 | 21 |
| cieco | `scripts/hook_eval_cases_it_blind.json` | holdout | 81 | 47 | 34 |

Il dev è sovra-adattato (hook 18/19). Il cieco è stato creato nella fase 01_casi (test `tests/test_blind_cases.py`). Baseline hook sul cieco: named 25/47, R@1 18 (0.38), R@3 0.51, MRR 0.441, noise 93, negNamed 3/34.

## 3. Esperimenti

### A. e5 + RRF (solo dev)

- Ipotesi: embedding multilingue fuso con bm25 (RRF) migliora il ranking.
- Configurazione: `intfloat/multilingual-e5-small`; fusioni RRF k=20/40/60 e union15.
- Riproduzione: `node scripts/e5_rrf_dump.cjs <repo> scripts/hook_eval_cases_it.json dev dev_dump.json`, poi `python scripts/e5_rrf_proto.py dev_dump.json` (test: `tests/test_e5_rrf_proto.py`).

| Dev (19 positivi) | named | MRR |
|---|---|---|
| base hook | 18/19 | 0.842 |
| e5 da solo | 13/19 | 0.632 |
| RRF k=20/40/60 | 17/19 | 0.807 |
| union15 | uguale a e5 | non registrato |

AUC dei segnali di astensione sul dev: s1 0.55, z1 0.41, margin 0.60, intent LOO 0.995 (smentito sul cieco, vedi E).

Conclusione: e5 non migliora il ranking sul dev.

### B. Traduzione IT->EN della query

- Ipotesi: tradurre il prompt in inglese aumenta il recall dell'indice inglese.
- Configurazione: `Helsinki-NLP/opus-mt-it-en` (Marian, CPU). Latenza: caricamento 2.8 s, p50 388 ms, p95 660 ms. Traduzioni dei 150 prompt in `docs/experiments/data/it_en_translations.json`.
- Riproduzione: `FSR_HOME=<home> node docs/experiments/data/mt_variants_eval.cjs <repo> <dir con trans.json>` (script d'archivio: legge `trans.json` nella directory indicata, quindi copia lì `docs/experiments/data/it_en_translations.json` con quel nome).

Risultati sul cieco (dev: non registrato per variante):

| Variante | named | MRR | noise | negNamed |
|---|---|---|---|---|
| hook (baseline) | 25/47 | 0.441 | 93 | 3/34 |
| concat (orig+trad) | 30/47 | 0.502 | 138 | 12/34 |
| solo traduzione | 27/47 | 0.465 | 119 | 9/34 |
| traduzione con ripiego sul prompt | 27/47 | non registrato | 131 | 10/34 |

Conclusione: la traduzione aumenta il recall, ma raddoppia circa il rumore e quadruplica i negativi con nomi.

### C. Tetto di recall (fase 02_recall)

- Ipotesi: quanti positivi stanno nel pool dei primi K candidati FTS.
- Riproduzione: `node scripts/recall_at_k.cjs scripts/hook_eval_cases_it_blind.json --split holdout --trans docs/experiments/data/it_en_translations.json` (test: `tests/test_recall_at_k.py`).

| Set | Variante | @3 | @10 | @20 | @30 |
|---|---|---|---|---|---|
| dev (19) | orig | 18 | 18 | 18 | 18 |
| dev (19) | orig+trad | 19 | 19 | 19 | 19 |
| cieco (47) | orig | 25 | 36 | 40 | 43 |
| cieco (47) | orig+trad | 29 | 39 | 43 | 44 |

Mancati @20 anche con traduzione (4): review di una PR, schedulazione oraria su Vercel, onboarding di una codebase, scelta di architettura (etichetta dubbia).

Conclusione: un giudice di fase 2 sui primi 20 ha margine; il resto richiede lavoro sull'indice (classificazione per tecnologia e scopo).

### D. Giudice cross-encoder (fase 03_judge)

- Ipotesi: un cross-encoder sui primi 20 candidati ordina meglio di bm25; una soglia sul punteggio permette di astenersi.
- Configurazione: `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` sul pool bm25 orig+trad top-20; soglie fissate sul dev (rerank-thr -0.137, rerank-thr-trans -0.352).
- Riproduzione (test: `tests/test_judge_eval.py`):

```
node scripts/recall_at_k.cjs scripts/hook_eval_cases_it.json --split dev --trans docs/experiments/data/it_en_translations.json --dump .icm/it-mt/03_judge/dev_dump.json
node scripts/recall_at_k.cjs scripts/hook_eval_cases_it_blind.json --split holdout --trans docs/experiments/data/it_en_translations.json --dump .icm/it-mt/03_judge/blind_dump.json
python scripts/judge_eval.py .icm/it-mt/03_judge/dev_dump.json .icm/it-mt/03_judge/blind_dump.json
```

| Set | Variante | named | R@1 | MRR | noise | negNamed |
|---|---|---|---|---|---|---|
| dev | bm25-top3 | 19/19 | 15 | 0.886 | 90 | 19/21 |
| dev | rerank-top3 | 17/19 | 14 | 0.816 | 91 | 19/21 |
| dev | rerank-thr | 15/19 | 13 | 0.737 | 10 | 0/21 |
| dev | rerank-thr-trans | 15/19 | 14 | 0.763 | 8 | 0/21 |
| cieco | bm25-top3 | 29/47 | 19 | 0.496 | 199 | 33/34 |
| cieco | rerank-top3 | 39/47 | 30 | 0.716 | 187 | 33/34 |
| cieco | rerank-thr | 19/47 | 18 | 0.394 | 11 | 0/34 |
| cieco | rerank-thr-trans | 15/47 | 14 | 0.309 | 14 | 0/34 |

Costo: 3m46s per 128 casi x 2 query x 20 coppie su CPU, circa 0.9 s per prompt a modello caldo.

Conclusione: il reranker ordina molto meglio (39/47 contro 25/47 dell'hook), ma il punteggio non separa "serve" da "non serve" con una soglia tarata su 40 casi dev saturi. Serve un'astensione separata davanti al rerank-top3. Haiku come giudice non è stato misurato: manca una chiave API.

### E. Gate d'intento e5 (fase 04_gate)

- Ipotesi: un gate a centroidi e5 decide se serve uno strumento, davanti al rerank-top3.
- Configurazione: centroidi sui 40 casi dev; soglia da LOO dev = 0.0087.
- Riproduzione (test: `tests/test_gate_eval.py`; dump come in D):

```
python scripts/gate_eval.py .icm/it-mt/03_judge/dev_dump.json .icm/it-mt/03_judge/blind_dump.json
```

AUC del gate: dev LOO 0.995, cieco 0.880.

| Set | Variante | named | R@1 | MRR | noise | negNamed |
|---|---|---|---|---|---|---|
| dev | gate+rerank-top1 | 14/19 | 14 | 0.737 | 6 | 1/21 |
| dev | gate+rerank-top2 | 17/19 | 14 | 0.816 | 19 | 1/21 |
| dev | gate+rerank-top3 | 17/19 | 14 | 0.816 | 39 | 1/21 |
| dev | gate+bm25-top3 | 19/19 | 15 | 0.886 | 38 | 1/21 |
| cieco | gate+rerank-top1 | 20/47 | 20 | 0.426 | 15 | 4/34 |
| cieco | gate+rerank-top2 | 23/47 | 20 | 0.457 | 41 | 4/34 |
| cieco | gate+rerank-top3 | 28/47 | 20 | 0.493 | 68 | 4/34 |
| cieco | gate+bm25-top3 | 22/47 | 15 | 0.383 | 76 | 4/34 |
| cieco | hook (baseline) | 25/47 | 18 | 0.441 | 93 | 3/34 |
| cieco | rerank-top3 senza gate | 39/47 | 30 | 0.716 | 187 | 33/34 |

Il gate blocca 16 positivi chiari del cieco (review di PR, sicurezza, Gradle, Prisma, ...) e lascia passare 4 negativi. Conclusione: 19 positivi dev non bastano come centroide; servono più dati etichettati o un classificatore diverso.

## 4. Registro degli usi del set cieco

| # | Uso | Fase |
|---|---|---|
| 1 | baseline hook | 01_casi |
| 2 | varianti di traduzione | B |
| 3 | tetto di recall | 02_recall |
| 4 | giudice | 03_judge |
| 5 | gate | 04_gate |

Il set non è più vergine: serve un nuovo set per la conferma finale e non va usato per tarare soglie.

## 5. Stato e prossimi passi

- Migliore ordinamento osservato: rerank-top3 (39/47), ma senza astensione (negNamed 33/34). Il gate attuale riduce negNamed a 4/34 ma perde recall (28/47).
- Prossime opzioni aperte:
  - classificatore d'intento addestrato su qualche centinaio di prompt etichettati;
  - LLM come filtro (serve una chiave API o il via libera all'uso della CLI claude);
  - classificazione dell'indice per tecnologia e scopo;
  - demone sempre attivo con runtime più veloce (ONNX/quantizzazione).

## 6. File e artefatti

| Percorso | Contenuto |
|---|---|
| `scripts/hook_eval.cjs` | valutazione dell'hook |
| `scripts/hook_eval_cases_it.json` | casi dev |
| `scripts/hook_eval_cases_it_blind.json` | casi ciechi |
| `scripts/e5_rrf_dump.cjs` | dump per A |
| `scripts/e5_rrf_proto.py` | prototipo e5 + RRF |
| `scripts/recall_at_k.cjs` | recall@K e dump (C) |
| `scripts/judge_eval.py` | giudice (D) |
| `scripts/gate_eval.py` | gate (E) |
| `docs/experiments/data/it_en_translations.json` | traduzioni IT->EN dei 150 prompt |
| `docs/experiments/data/mt_variants_eval.cjs` | varianti di traduzione (B) |
| `tests/test_experiments_doc.py` | test di questo registro |

Gli output grezzi di fase (dump, report, `judge.txt`, `gate.txt`) stanno in `.icm/it-mt/` (gitignored) e non sono versionati.
