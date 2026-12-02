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

## 7. Verifica del ramo `exp/retrieval-it` (30 novembre 2026)

### Cosa è cambiato

| Commit | Modifica e motivazione |
|---|---|
| `03f6b5c` | Aggiunge la valutazione IT, un insieme di casi tenuto da parte e gli esperimenti A–E. Misura separatamente il ranking e la capacità di astenersi. |
| `3520e61` | Riconosce anglicismi flessi in italiano, come *deployare* e *committato*. Raggruppa le espansioni per parola, pesa a 0,7 la copertura ottenuta solo tramite traduzione e permette di filtrare espansioni troppo comuni. Il punteggio di ordinamento BM25 continua a ricevere ogni variante come termine distinto. |
| `da4f895` | Aggiunge `review-agents` per salvare descrizioni, etichette e parole chiave riviste. I dati alimentano l'indice e invalidano il suo fingerprint. Il nome effettivo dell'agent rimane utilizzabile dal tool Agent. |

### Dati e criteri

Il catalogo storico da 569 voci non è disponibile nel checkout. Ho ricostruito due indici con il percorso reale di indicizzazione, 518 voci con ECC e Caronte e 590 aggiungendo Vercel e Cloudflare. Il primo ha 6 casi senza alcuna etichetta disponibile sul replay da 47 positivi. Il secondo copre tutte le etichette alternative necessarie per contare ogni caso, senza scarti in indicizzazione. Main e branch sono sempre confrontati sullo stesso indice.

Dopo lo screening sui set già usati, ho congelato due conferme sintetiche prima di eseguirle, rispettivamente 52 e 48 richieste IT/EN. Le domande negative includono richieste di trascrizione e riscrittura che citano termini tecnici. Le etichette sono state assegnate prima di vedere le risposte del ranking. Nessun campione costituisce una valutazione umana su traffico reale. Il criterio di promozione richiede migliorare named o MRR in italiano senza perdere l'altra metrica, non aumentare noise o negNamed e non peggiorare le metriche EN. La verifica sui due cataloghi riduce il rischio di scegliere una variante che dipende dalla composizione dell'indice.

### Risultati

| Catalogo e set | Variante | Named | R@1 | MRR | Noise | NegNamed |
|---|---|---:|---:|---:|---:|---:|
| 590, holdout IT originale | Main | 7/12 | 6 | 0,542 | 23 | 5/17 |
| 590, holdout IT originale | Branch | 12/12 | 10 | 0,917 | 19 | 0/17 |
| 590, replay IT ampio | Main | 24/47 | 19 | 0,443 | 90 | 3/34 |
| 590, replay IT ampio | Branch | 25/47 | 18 | 0,442 | 94 | 3/34 |
| 590, replay IT ampio | Traduzione concatenata | 30/47 | 19 | 0,502 | 139 | 14/34 |
| 590, replay IT ampio | Filtro DF 5% | 25/47 | 21 | 0,481 | 67 | 1/34 |
| 590, replay IT ampio | BM25 per concetto con bonus al nome, minimo 2 concetti | 26/47 | 23 | 0,521 | 46 | 0/34 |
| 518, replay IT ampio | Branch | 23/47 | 17 | 0,422 | 87 | 2/34 |
| 518, replay IT ampio | 7 descrizioni agent riviste | 21/47 | 16 | 0,390 | 90 | 2/34 |
| 518, replay IT ampio | Cross-encoder ONNX, primi 3 | 38/47 | 26 | 0,660 | 188 | 33/34 |
| 518, replay IT ampio | Cross-encoder ONNX con gate e5 | 30/47 | 20 | 0,518 | 82 | 5/34 |

- L'espansione con traduzione archiviata aumenta il tetto di recall@20 sul catalogo esteso da 39 a 43 su 47. La selezione successiva è il collo di bottiglia. Sul catalogo da 518 voci, il cross-encoder porta 38/47 nei primi tre con 33/34 negativi nominati. Il gate e5 riduce i negativi a 5/34, a fronte dei 2/34 dell'hook. Il reranking CPU quantizzato su 20 candidati ha richiesto circa 531 ms al p95 a modello caldo (20 misure), contro circa 4 ms per la sola ricerca lessicale sul replay. e5 + RRF sul dev ha raggiunto 12/19 contro 13/19 dell'hook.
- Il filtro DF al 5% migliora il replay, ma sulla prima conferma IT del catalogo esteso passa da 13 a 12 positivi. Il filtro di due corrispondenze riduce il rumore sulla prima conferma IT da 78 a 47, a pari 13/20, ma perde un positivo sul replay di entrambi i cataloghi. La riserva agent, i ripieghi e le combinazioni sono nel registro delle misure.
- Il ranking per concetto prende il massimo BM25 tra la parola originale e le sue espansioni, poi somma i concetti distinti e dà un bonus alle occorrenze nel nome. Nella prima conferma estesa passa da 13 a 15 su 20 positivi IT e da 78 a 38 suggerimenti fuori etichetta. In EN scende da 5 a 4 su 6. La variante applicata solo ai prompt con almeno due marcatori italiani dimezza il rumore IT della seconda conferma. Sul catalogo da 518 voci, però, passa da 11 a 10 su 20 positivi. Sul catalogo da 590 resta a 10/20, sale da 7 a 10 primi posti e riduce i negativi nominati da 8/16 a 5/16, a parità di risultati EN.
- La review di sette agent è un esperimento circoscritto sulla qualità dei metadati. Il rebuild ha riconosciuto tutte le review. I risultati non giustificano una riscrittura massiva delle descrizioni.

### Modifiche consegnate

Il codice di produzione ora conserva il peso della copertura quando converte un hit nell'oggetto usato per l'iniezione. Prima di questa correzione la ricerca calcolava il peso, ma l'hook usava il conteggio intero al momento di caricare il corpo della skill. I nomi e il loro ordine coincidono sui 224 prompt usati per confrontare direttamente le due versioni dell'hook. Sul replay da 81 casi con il catalogo da 518 voci, i corpi iniettati fuori etichetta passano da 13 a 10, i casi con un corpo atteso da 9 a 8 e il contesto totale da 147.364 a 134.936 byte. Le misure contano il contesto emesso, non token effettivi. L'evaluator conta in `body` solo skill e comandi, perché gli agent ricevono una descrizione. I pin delle due fixture sperimentali ora corrispondono ai byte LF di `config-v1.json`, come richiesto dal test.

Nessuna nuova strategia di ranking ha superato tutti i controlli. Rimangono da validare il ranking per concetto e il riconoscimento dell'intento di trasformare testo citato, su dati raccolti prima della taratura e con etichette riviste. Le prove di questo giro misurano l'hook e l'indice in locale. L'uso effettivo dei suggerimenti da parte di Claude Code richiede una verifica sul client.

### Riproduzione

Il [pacchetto di verifica](data/retrieval-it-recheck/README.md) include la costruzione dei cataloghi, le revisioni delle dipendenze, i casi congelati, gli script e le misure aggregate per 29 configurazioni lessicali, inclusi i controlli. Il run ICM locale ha contratti e ricevute nel percorso `.icm/retrieval-it/`.

## 8. Matrice combinata per skill, agent e comandi

Run ICM `retrieval-combinations-001`, sullo stesso catalogo esteso da 590 elementi. Screening su 324 richieste, 104 varianti di pool, 995 politiche di selezione e 36 varianti di cross-encoder. Conferma su 53 richieste IT/EN congelate prima dello screening, con 15 configurazioni dichiarate prima di calcolare le predizioni. Per i tre casi multi-tool, la misura di completezza richiede una corrispondenza per ciascun gruppo atteso.

### Generazione dei candidati

| Pool | Replay IT @20, 47 positivi | Suite agent @20, 45 positivi | Conferma IT precedente @20, 40 positivi |
|---|---:|---:|---:|
| BM25 attuale, prima della selezione | 39 | 44 | 35 |
| BM25 con schede distinte | 41 | 44 | 37 |
| BM25 con schede e alias bilingui | 42 | 44 | 38 |
| Campi con stemming italiano | 42 | 45 | 36 |
| BM25 e traduzione in canali separati a quote | 44 | 44 | 35 |
| Tool-Embed-0.6B | 34 | 39 | 33 |
| Qwen3-Embedding-0.6B | 45 | 44 | 39 |
| BM25 con due indici ed e5 su scheda compatta | 45 | 44 | 38 |
| BM25 con due indici e Qwen3 | 46 | 44 | 40 |
| BM25 con traduzione separata ed e5 per campo | 47 | 44 | 37 |

Questi valori sono copertura del pool. Il primo numero del replay è 39 perché la valutazione limita il pool a 20 prima di applicare le soglie dell'hook. Traduzione archiviata e Qwen sono complementari. I migliori risultati su un singolo set non costituiscono da soli una scelta per produzione.

### Latenza e varianti scartate

- Il doppio BM25 con fusione RRF a catalogo già aperto ha p95 **1,29 ms** su 567 misure SQLite nello stesso processo. Il valore non include startup Node, apertura database o generazione del contesto.
- Il percorso e5 quantizzato, con vettori del catalogo già calcolati, ha p95 caldo **9,1 ms** per l'encoding di una query. Qwen3 e Tool-Embed in BF16 su CPU hanno p95 caldo di circa **279 ms** e **428 ms**, misurati con carico concorrente. Hanno richiesto circa 10 minuti ciascuno per costruire i vettori del catalogo durante lo screening.
- MiniLM sui primi 8 candidati mostra il tool atteso in **34/47** casi e un nome su **23/34** negativi quando viene usato sempre. Sui soli prompt senza risultati dell'hook sale da **25/47 a 26/47**, a pari **3/34** negativi e con un nome in più fuori etichetta. Il reranking di 20 candidati misurato durante lo screening ha p95 di circa **923 ms** sul replay, con carico concorrente.
- Lo snapshot del grafo contiene 332 archi consultivi `related_to`. L'espansione a un salto e budget fisso di 20 ha prodotto al più **39/47** su BM25, pari alla baseline del pool, e in una variante è scesa a **38/47**.

### Conferma e decisione

La correzione del banco prova usa il tipo effettivo di `sources.json`. La tabella SQLite rappresenta come skill anche agent e comandi, quindi leggere quella colonna per il routing aveva invalidato il primo confronto per tipo. Ho rieseguito il confronto con le configurazioni congelate e corretto anche l'evaluator che conta i corpi iniettati.

| Configurazione | IT, completi /22 | IT, negativi nominati /12 | IT, rumore | EN, completi /11 | EN, negativi nominati /8 | EN, rumore |
|---|---:|---:|---:|---:|---:|---:|
| Hook attuale | 8 | 9 | 63 | 9 | 6 | 40 |
| Hook con filtro di trasformazione del testo | 8 | 3 | 45 | 9 | 1 | 23 |
| **Hook con filtro e BM25 strutturato quando il tipo è esplicito** | **10** | **3** | **27** | **10** | **1** | **14** |
| Hook con recupero lessicale bilingue e routing supervisionato | 10 | 3 | 45 | 9 | 1 | 23 |
| Hook con pool e5 e routing supervisionato | 12 | 3 | 44 | 10 | 1 | 22 |

La terza riga (`fields-typed-type-only12`) è la scelta per il percorso automatico. Il filtro intercetta alcune richieste esplicite di trasformazione del testo. Quando viene chiesto un singolo tipo, BM25 interroga le schede strutturate per quel tipo e restituisce al massimo due candidati con `-bm25 >= 12`. Se non trova candidati qualificati o la richiesta è composta, il prototipo ricade sul ranking dell'hook. Sul nuovo IT i comandi completi passano da **0/4 a 2/4**, gli agent restano **5/8** e i multi-tool **2/2**. I casi centrati nella suite storica degli agent restano **42/45**. La variante e5 con routing vince sul recall IT fresco, ma lo stesso filtro produce **7/34** negativi con suggerimenti sul replay storico, rispetto ai **3/34** della baseline.

Per una ricerca esplicita a più ampio raggio, il pool dei due BM25 con e5 su scheda compatta copre **45/47** sul replay e **20/22** casi completi sul nuovo IT. Con Qwen e quote fra i canali, il pool copre **22/22** richieste IT e **11/11** EN nella conferma. Sono risultati al top-20 interno. Prima di proporre un nome bisogna ancora applicare la selezione.

La prova supplementare genera traduzioni per i 34 prompt IT di conferma con Marian. Su 22 positivi, concatenare la traduzione scende da **18/22 a 17/22** di copertura a 20. RRF su due liste separate arriva a **21/22**. La combinazione lessicale con e5 per campo cresce da **20/22 a 21/22** aggiungendo la traduzione, a un costo p95 di circa **1.107 ms** per tradurre una query. Può servire nella ricerca su richiesta se il tempo è accettabile.

Quando serve un compromesso tra copertura e tempo, l'esperimento sostiene **BM25 strutturato con filtro d'intento e tipo esplicito nell'hook**, e **BM25 + e5 come ricerca su richiesta**. I risultati sono locali, su casi sintetici e replay. Il runtime di produzione e la configurazione del client restano quelli della baseline.

[Dataset, ricette, metriche e gate](data/retrieval-combinations/README.md).

## 9. Accordo BM25–e5 e richieste composte

Promuovere un candidato sostenuto da entrambi i ranking porta il primo risultato corretto da 18 a 25 su 47 nel replay italiano. Nella nuova verifica bilingue da 38 casi il contributo incrementale è una richiesta completa in più (17/24 → 18/24), con 5/14 negativi attivati in entrambi i casi. La scomposizione per tipo migliora la completezza delle richieste con due azioni esplicite. Sul test finale da 14 richieste multi, la ricerca sulla frase intera ne completa 2, la scomposizione conservativa 4 e il rilassamento della soglia per accordo 7. Quest'ultimo guadagno riguarda l'inglese e si accompagna a errori di specializzazione nel replay italiano.

[Decisione, casi, predizioni e istruzioni di riproduzione](data/selection-agreement/README.md).
