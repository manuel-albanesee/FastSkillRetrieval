# FastSkillRetrieval 1.0 | Piano di sviluppo e accettazione con Caronte

**28 dicembre 2026 · Piano proposto, con baseline eseguita · Per il manutentore e il coordinatore Caronte**

| Riferimento congelato | Revisione |
|---|---|
| [FastSkillRetrieval 0.4.2](https://github.com/manuel-albanesee/FastSkillRetrieval/tree/a7e1d3063d35fd8d802b85e801c76ab85aec8a4a) | `a7e1d3063d35fd8d802b85e801c76ab85aec8a4a` |
| [Caronte](https://github.com/manuel-albanesee/Caronte/tree/a7444ee3a891988853948f10fa59d083588ee4ca) | `a7444ee3a891988853948f10fa59d083588ee4ca` |
| Prima configurazione da qualificare | Claude Code, catalogo locale, IT ed EN valutati separatamente, Windows e Linux. Offline senza modelli obbligatori. |
| Compatibilità da preservare | CLI, integrazione Codex, MCP, installazione da Caronte, indici esistenti. Dichiarare la qualità per ciascun client solo dopo una prova dedicata. |

## 1. Decisione e ordine dei lavori

La prima consegna è rendere il comportamento attuale ripetibile e verificabile da Caronte. L'inglese è utilizzabile in beta per richieste semplici. Su richieste con due strumenti la configurazione di base ne trova entrambi solo in 6 casi inglesi su 20. Conviene intervenire prima sul tipo di risorsa e sulla selezione per singola azione. Non rendere obbligatorio un modello semantico finché manca una prova del beneficio netto.

**Tre criteri indipendenti.** La correttezza software richiede test e recupero dopo guasti. La qualità del retrieval richiede casi nuovi e annotati. Il risparmio di token richiede contatori del client e confronti a parità di funzionalità. Un risultato positivo in una categoria non chiude le altre. La precedente stima di maturità dell'80% non è un criterio di rilascio.

| Incremento | Dipende da | Consegna verificabile | Stima, giorni persona |
|---|---|---|---:|
| R00 | — | Mappa ICM, ambienti separati e replay di riferimento | 2–3 |
| R01 | R00 | Audit del codice esistente, CI minima, ricevute Python e Node | 3–5 |
| R02 | R00 | Protocollo v2 e dataset bloccato, con revisione indipendente | 5–9 |
| R03 | R01, R02 | Diagnosi dei mancati recuperi, selezione per tipo e lingua | 4–7 |
| **R03b** | R03 | **Catalogo ICM di skill, subagent e comandi e confronto del retrieval per percorso (§ 6.1)** | **4–7** |
| R04 | R03, R03b | Richieste composte e confronto con E5 facoltativo | 4–8 |
| R05 | R01 | Pubblicazione sicura degli indici, privacy e learning | 4–7 |
| R06 | R02, R03 | Strumentazione token, contesto e latenza, pilota reale | 3–6 |
| R07 | R04–R06 | Prova cieca, attività reali, pacchetto e integrazione Caronte | 4–7 |

**Totale indicativo di 33–59 giorni persona** per il primo ciclo, inclusi il pilota del catalogo gerarchico e la verifica. La stima copre la modalità di riferimento alle risorse installate. L’adattatore per pubblicare definizioni proprie dai percorsi gerarchici è un’estensione facoltativa da stimare dopo le prove di compatibilità. Esclusi attese esterne, costi dei modelli, campagne aggiuntive e ulteriore ricerca se le soglie restano lontane. R02 e R05 possono avanzare durante altri lavori in worktree separati. Un solo autore scrivibile per worktree. Evitare di cambiare algoritmo e valutatore nella stessa PR.

Il piano riprende `plans/FastSkillRetrieval_Completamento_ECC.md`. R00–R02 coprono C01–C04, R03–R04 C05, R06–R07 C06–C10, R05–R07 C11–C12. Conservare identificatori e risultati precedenti. Verificare ogni residuo tramite prova corrente.

## 2. Baseline riprodotta durante l'analisi

Linux, Python 3.13.5, Node 24.24.0, dipendenze `dev` e `compound`. Catalogo storico ricostruito alle revisioni di `docs/experiments/data/retrieval-it-recheck/README.md`. Pubblicate 590 risorse, 399 skill, 87 agent e 104 comandi, nessuno scarto. Risultati inclusi nel kit.

| Casi di archivio | Inglese, 65 | Italiano, 86 | Soglia proposta per ogni lingua |
|---|---:|---:|---:|
| Richieste singole, prima posizione | 17/23 · 73,9% | 15/37 · 40,5% | ≥75% |
| Singole, entro le prime tre | 17/23 · 73,9% | 16/37 · 43,2% | ≥90% |
| Composte, tutti i gruppi | 6/20 · 30% | 4/21 · 19,0% | ≥80% |
| Negativi con almeno un suggerimento | 1/22 · 4,5% | 1/28 · 3,6% | ≤5% |
| Composte con zero / uno / due gruppi corretti | 8 / 6 / 6 | 6 / 11 / 4 | Diagnosi |
| Nomi fuori etichetta su tutti i casi | 79 | 106 | Sorvegliare il rumore per richiesta |

Una singola accetta alternative equivalenti. Una composta richiede almeno un nome per **ogni** gruppo, tra tutti i nomi mostrati, massimo cinque in questa configurazione. Il campione contiene richieste sintetiche già consultate. Nessun duplicato letterale normalizzato e nessun gruppo interamente assente dal catalogo. Possibili famiglie semanticamente correlate. Non si deduce un vantaggio intrinseco dell'inglese da due campioni diversi. Su 22 negativi un solo errore aggiuntivo porterebbe la quota al 9,1%.

**Come è stata fatta la verifica.** `scripts/hook_eval.cjs` richiama `search` e `renderHits`. Il kit misura anche `run` in `src/fastskillretrieval/assets/fsr-hook.cjs`, incluse tassonomia Claude e decisione d'intento. Per ognuno dei 151 casi il contesto restituito dal processo Node separato coincide con quello della chiamata strumentata. Sessioni indipendenti, learning spento, profilo base, E5 e indice distillato disattivati. Nessuna chiamata a Claude. I nomi sono gli ID `shown_candidates` prima del taglio del testo. Il verificatore futuro deve controllare anche la visibilità finale. La prova non attesta che il modello adoperi la risorsa.

**Latenza osservata.** P95 di 142,3 ms nel replay allegato e 113,1 ms nella ripetizione in clone isolato, su 151 avvii di Node per giro, dopo letture preparatorie. Nei due run il tempo comprende avvio, stdin/stdout e logica dell'hook. Cache del filesystem non controllata, nessuna sessione persistente, host Claude escluso. Il risultato resta provvisorio.

**Qualità software.** 504 test superati, un test MAX_PATH saltato su Linux. `coverage run --branch` riporta 80% aggregato Python, con `compound.py` al 72%, `agent_index.py` all'84%, `install_agent.py` al 91%. Il JavaScript e il mod TypeScript richiedono misure autonome. Rilevazione Ruff precedente sulla stessa revisione, 305 rilievi su src, tests e scripts, 277 per lunghezza riga. Rigenerare il dettaglio in CI.

### 2.1 Esperimenti diagnostici, senza modifiche al prodotto

| Variante | EN primo / top 3 | IT primo / top 3 | Composte EN / IT | Falsi positivi EN / IT |
|---|---:|---:|---:|---:|
| Base | 17 / 17 | 15 / 16 | 6 / 4 | 1 / 1 |
| Filtro d'intento spento | 17 / 17 | 15 / 16 | 6 / 4 | 16 / 17 |
| Tassonomia spenta | 12 / 16 | 12 / 15 | 4 / 4 | 1 / 1 |
| `typed`, precedenza al tipo esplicito | 18 / 19 | 18 / 18 | 6 / 4 | 1 / 1 |
| `pilot`, primo risultato per clausola e tipo | 17 / 17 | 15 / 16 | 6 / 5 | 1 / 1 |

Le ultime due righe simulano solo la scelta dei nomi, dopo ispezione degli errori. `typed` recupera i comandi Go e Kotlin, ma i nomi fuori etichetta salgono da 79 a 83 in EN e da 106 a 111 in IT. `pilot` riduce il rumore a 68 e 94 senza migliorare le composte EN. **Mantenere attivo il filtro d'intento.** Verificare la sostituzione di candidati deboli a budget costante, evitando di aggiungere indiscriminatamente risultati.

## 3. R00 · Adozione di ICM su un progetto esistente

### 3.1 Separare chi sviluppa da ciò che viene misurato

`CLAUDE.md` contiene già il blocco gestito dal kit. `.gitignore` esclude `.icm/` e `.claude/`. Nel checkout non ci sono contratti ICM tracciati. Ciò non esclude run locali sul PC di sviluppo. Inventariarli prima di installare o spostare file.

Caronte in `fsr-setup.cjs` fissa `1fcf827115c6ccb5221bd4725ba11d422b9171d8`. Il confronto con 0.4.2 mostra modifiche a versioni, documentazione e automazione, senza delta nella logica del retrieval. Questa coincidenza può finire al primo intervento.

1. Preparare un clone di laboratorio pulito e un ambiente di sviluppo separato. Registrare SHA, versioni, `git status`, percorso di Python, `fastskillretrieval.__file__`, hook effettivo, firma del catalogo e digest degli asset.
2. Nell'ambiente di sviluppo verificare `caronte install-project --dry-run`. Ispezionare il delta, installare con `caronte install-project` e verificare con `caronte install-project --verify`. Esigere `verified: true` per il profilo completo. Eseguire `caronte formal doctor --json` e `caronte isolate status`. Conservare il risultato effettivo, distinguendo modalità osservativa, dipendenza assente e controllo superato.
3. Lasciare a Caronte la sua copia di servizio in `.caronte/.fsr` se non sovrascritta dall'ambiente. Nel laboratorio usare una venv dedicata e `FSR_HOME` temporanea esplicita, profili utente fittizi, nessun accesso allo stato personale. Fallire il test se il modulo o il processo risolvono la copia gestita da Caronte. Per la prova wheel uscire dalla root e disabilitare PYTHONPATH ereditato.
4. Preservare `.icm/retrieval-it`, gli esperimenti e i riferimenti esterni. Mai eseguire il bootstrap degli esperimenti nella home reale. Rollback del kit solo dopo anteprima `caronte rollback --dry-run` e controllo delle modifiche dell'utente.

### 3.2 Mandato proposto per `icm-architect`

> Modalità Restructure. Inventaria FastSkillRetrieval e costruisci una System map con un indice d'impatto. Per ogni processo elenca ingressi, simboli, dati persistenti, consumatori, invarianti, test e responsabilità. Distingui comportamento attivo, storico ed esperimento. Mantieni i percorsi pubblici e il blocco gestito in CLAUDE.md. Proponi la mappa vecchio percorso → destinazione → riferimenti → verifica → recupero prima di qualsiasi spostamento. Prima consegna esclusivamente additiva. Collega alla mappa una pipeline per qualificare una versione. Non copiare sorgenti nel catalogo e non promuovere log privati in Git.

Usare la [procedura di Caronte](https://github.com/manuel-albanesee/Caronte/tree/a7444ee3a891988853948f10fa59d083588ee4ca/.claude/skills/icm-architect) esplicitamente. Per l'esecuzione ricorrente usare `sviluppo-icm`. Nel kit attuale `architetto-icm` redige manifest e contratti con `CAPABILITY: icm`, `ICM_RUN` e senza `ICM_STAGE` per la progettazione. Il coordinatore rilegge ogni comando di verifica prima di autorizzarne l'esecuzione.

| Percorso proposto | Contenuto | Gestione |
|---|---|---|
| `AGENTS.md`, `CONTEXT.md` | Routing sintetico e convenzioni di sviluppo. Rimando da CLAUDE.md fuori dal blocco gestito | Git |
| `docs/icm/mappa/` | Inventario e impatto per dati, processi e interfacce | Git |
| `docs/icm/release/` | Modelli di contratto e manifest, regole di accettazione | Git |
| `docs/requisiti/` | Un requisito versionato per comportamento con criteri AC e riferimenti alle prove | Git |
| `.icm/fsr-1-0/<run>/` | Contratti istanziati, snapshot, run.json, evidenze, stato e log | Locale, già ignorato |
| `docs/validation/` | Rapporto depurato, manifest delle versioni e digest degli artefatti ammessi | Git solo dopo revisione |

**Mappa minima.** Collegare inventario → staging → indice → selezione → consegna → feedback. Per esempio, un cambiamento a `agent_index.stage` impatta `sources.json`, prefissi, `describe`, `coding_taxonomy.index_facets`, `compound.build` e i nomi attesi dai test. Separare da questo percorso `registry.py`, `server.py` e il contratto MCP. Verificare anche `install_agent.py`, `pyproject.toml`, `MANIFEST.in` e i consumatori in Caronte.

**Prova di uscita.** Da una sessione pulita localizzare con l'entry point e al massimo altre due letture i test di un cambio di tassonomia. Eseguire il controllo dei link, il replay e un test di invalidazione. Una modifica al contratto o al risultato deve rendere obsoleta la ricevuta. Rimuovere solo le aggiunte della PR per tornare alla situazione precedente. Nessuno spostamento di `src/` o `tests/` richiesto.

**Estensione della mappa per R03b.** Aggiungere al mandato di `icm-architect` l'inventario delle radici native e la progettazione di `fsr-catalog/`. Documentare chi mantiene le schede, dove si trova la definizione originale e come il percorso contribuisce al retrieval. Per la prima prova limitarsi a riferimenti in una radice separata. In R00 mantenere invariato l'indice della baseline.

### 3.3 Regole di consegna da applicare a ogni PR

- Scrivere il requisito secondo `docs/requisiti/README.md` di Caronte. Esempio `selezione-comando-esplicito.md` con AC-01 sul tipo corretto, AC-02 sui negativi citati, AC-03 sul budget. Ogni criterio è legato a un test nominato. `requirements.cjs status` può risultare verde anche per criteri mai accettati. Contarli a parte.
- Preparare input immutabili per le fasi precedenti. Ogni manifest dichiara contratto, file esatti, dipendenze, outputs, profilo, classe e comando verificatore. Niente glob. I file modificabili del piano di consegna devono essere output della fase. Tenere separati i run che cambiano lo stesso sorgente.
- Coordinatore, in ordine, `icm.cjs status`, `gate`, `delivery.cjs plan`. Brief con OBIETTIVO, INPUT, FATTI, VINCOLI, USCITA, VERIFICA, metadati ICM, percorsi autorizzati, riuso, strumenti e REVIEW_ID. Il worker esegue il solo `delivery.cjs check` mirato. Per nuovi comportamenti richiedere rosso poi verde, per refactoring verde prima e dopo. Controllare che la copia della baseline non importi il checkout aggiornato tramite installazione editable.
- Il coordinatore registra `handoff`, esegue `review`, legge il diff inclusi i test, verifica ricevute fresche e i criteri. Solo dopo esegue la suite completa, il controllo ICM e registra la prova. Per l'autopilota produrre `quality.json` e `review.json` con gli strumenti previsti e usare `quality-receipt.cjs check`. Nessuna ricevuta scritta a mano.
- Per un criterio fallito bloccare i dipendenti, registrare il primo caso riproducibile, riaprire un piano sul delta e ripetere i controlli invalidati. Le prove formali di Caronte riguardano il processo di consegna. Per FSR modellare separatamente gli invarianti di pubblicazione e rollback in R05.

## 4. R01 · Recuperare i controlli mancanti sul codice preesistente

**PR 01, caratterizzazione.** Generare una matrice per file con complessità, copertura di rami, duplicazioni, dipendenze, rischio, test che falliscono quando si rompe il comportamento e proprietario della correzione. Partire da scritture su disco, isolamento di progetto, permessi, configurazioni utente e consegna del contesto. Usare `tools/static-analysis/lint.cjs scan` del kit dove installato e conservare separato il report Ruff della configurazione FSR. Nessuna correzione stilistica massiva mescolata a cambi funzionali.

```bash
uv sync --frozen --extra dev --extra compound --python 3.13
uv run --no-sync python -m coverage run --branch -m pytest -q -rs
uv run --no-sync python -m coverage report
uv run --no-sync ruff check src tests scripts --output-format json > ruff-baseline.json
uv build
```

Ruff restituisce un codice diverso da zero con rilievi. Acquisirlo e distinguere violazioni da errori del tool. Conservare il debito esistente con impronta regola, file e contesto. Impedire nuovi rilievi, rimuovere prima import inutilizzati e verificare ogni `zip` senza `strict` con input di lunghezza diversa. Non imporre `strict=True` quando il troncamento è intenzionale.

**PR 02, test mancanti.** Aggiungere prove Node dirette per `search`, `run`, `renderHits`, `fsr-intent.cjs` e tassonomia. Conservare i test Python che avviano Node come integrazione. Misurare separatamente coverage V8 su CJS e test del mod `register.test.ts` nell'host compatibile con `claude-code/testing`. L'esecuzione di pytest non dimostra copertura TS. Usare pytest e Node con piani mirati distinti, `ub-quality` e ricevute collegate ai file realmente esercitati. Verificare che ogni runner raccolga almeno un test.

**Soglie iniziali proposte.** Non peggiorare la copertura aggregata a perimetro costante. Richiedere almeno 90% delle righe modificate nella logica critica e test positivi e negativi di ogni invariante. Applicare mutation testing alle funzioni cambiate dove supportato dal kit. In alternativa introdurre guasti controllati in copia isolata, come invertire la soppressione o il confronto sul budget. Un mutante critico sopravvissuto impone test o equivalenza motivata e revisionata. Perdita di dati, contaminazione tra progetti e blocco del prompt impediscono la release anche se preesistenti.

**PR 03, CI.** Aggiungere `.github/workflows/ci.yml` su PR e push. Linux e Windows con Python 3.13, Node 22.5 al minimo dichiarato e Node 24, verifica esplicita di `node:sqlite` e FTS5. Se la versione minima richiede flag non passati dall'installer, correggere installazione oppure alzare il minimo documentato al primo verificato. Provare sia dipendenze base sia extra. Fallire per skip imprevisto, imporre esecuzione di MAX_PATH su Windows, separare eventuali limitazioni di permessi sui symlink. Verificare build da sdist e wheel, asset inclusi, reinstallazione idempotente, uninstall e conservazione delle configurazioni altrui. Pubblicare JUnit, copertura e report sanificati.

## 5. R02 · Protocollo di misura che impedisca di ottimizzare sul test

In `experiment.py` il validatore v1 fissa 30% sul catalogo, p95 300 ms, corpus `ecc/`, client Claude Code e task dichiarativi. `client_profiles.py` realizza `A_NATIVE`, `B_CURATED` e `C_FSR` con MCP. Questi profili rispondono a una domanda diversa dal confronto tra hook installato e catalogo nativo. Conservare i replay v1 e aggiungere `schemas/release-eval-v2.schema.json`, `scripts/release_eval.cjs` e verificatore `scripts/release_gate.py` con test dedicati. I nomi nuovi nel piano sono proposte.

1. Ogni riga deve avere ID, famiglia semantica, lingua, origine, split, client, catalogo, prompt sintetico o depurato, tipo di richiesta, gruppi indispensabili con alternative, esclusioni, motivazione e criterio osservabile. Esempio concettuale per un'azione doppia, `[["agent--python-reviewer"],["cmd--python-review"]]`. Un negativo ha zero gruppi. Riservare etichette distinte per strumenti mancanti nel catalogo.
2. Assegnare le famiglie prima della traduzione. Parafrasi, varianti e traduzioni restano nello stesso split. Il replay qui allegato è sviluppo/regressione. Due revisori concordano attesi e casi ambigui prima delle predizioni. Conservare hash di corpus, indice, selettore, modello, configurazione, dipendenze e file di valutazione. Vietare al learning l'accesso al set cieco.
3. Per il test finale raccogliere inizialmente **per lingua** 200 singole, 100 composte e 200 negativi, distinti da sviluppo e pilota. Coprire agent, comandi e skill, impliciti, omonimi, negazioni, citazioni, terminologia mista, cataloghi piccoli e grandi e prompt reali autorizzati. Decidere prima la quota per segmento. Pubblicare anche il dato sulle sole richieste naturali. Stimare, dal pilota, se servono più famiglie per precisione e potenza.
4. Registrare per caso top 20 prima del filtro, candidati dopo tassonomia, indicazione di soppressione, ordine dei nomi effettivamente visibili, gruppi coperti, corpo completo/parziale/assente, byte, tempi, errore e fallback. Identificare i candidati con ID stabile, origine e tipo. Non premiare un errore infrastrutturale come corretta astensione. Casi mancanti invalidano il run e vanno corretti.
5. Predefinire soglie sulle stime puntuali per ciascuna lingua. Su questo campione servono almeno 150/200 al primo, 180/200 nei tre, 80/100 composte complete, massimo 10/200 negativi attivati. Allegare intervalli Wilson al 95% per proporzioni e bootstrap appaiato per famiglia per i delta. Se l'intervallo attraversa la soglia, indicare incertezza e chiedere una replica indipendente prima di una promessa pubblica. Il test cieco consultato diventa storico al successivo ciclo.
6. Verificare il valutatore con fixture di alternative, duplicati, un solo gruppo recuperato su due, corpo tagliato, agente solo descritto, catalogo errato, esito nullo, timeout e perdita di una lingua. Un candidato ripetuto non può soddisfare due azioni diverse senza esplicita annotazione. Il verificatore deve respingere un report alterato anche se le medie sembrano plausibili.

**Esperimento da preregistrare per R03b.** Congelare le varianti D0–D4 del § 6.1.4 e le etichette del catalogo. Metrica primaria proposta, Recall@1 sulle richieste singole per lingua. Annotare prima del run il segmento con tipo esplicito, quello ambiguo e quello senza classificazione. Conservare il replay 0.4.2 per le regressioni e una seconda baseline sul commit R03 per isolare il contributo delle directory.

## 6. R03 · Migliorare le richieste singole

**PR 04, osservabilità.** In `assets/fsr-hook.cjs`, percorsi relativi a `src/fastskillretrieval/`, affiancare a `search` una modalità diagnostica riservata al benchmark. Oggi `minTerms=2`, soglia BM25 −12, rapporto relativo 0,6, tre posizioni globali e due riservabili agli agent. `strong` governa i corpi, non l'ammissione dei nomi. Salvare la prima ragione di perdita per ciascun atteso. Evitare scansioni aggiuntive nella configurazione standard.

| Primo punto di perdita | Sviluppo e verifica |
|---|---|
| Assente dall'indice | Controllare `collect_claude`, `stage`, collisioni, `_candidate`, plugin abilitati e firma. Classificare come problema di inventario. |
| Assente dai primi 20 prima delle soglie | Misurare richiamo del pool. Aggiungere termini da titolo, alias controllati e attività in `agent_quality.py`, `coding_taxonomy.py` e vocabolario. Se il pool resta sotto il 90%, il solo riordino di quei 20 non può raggiungere il target. |
| Presente ma scartato | Confrontare filtri assoluto, relativo e tipo con la stessa lista di partenza. Registrare rango prima e dopo, costo e falsi positivi. |
| Tipo o posizione errati | Applicare PR 05. Valutare top 1, top 3 e rumore a parità di budget. |
| Candidato soppresso o troncato | Distinguere decisione di `fsr-intent.cjs` da taglio di `capTotal` e deduplica della sessione. Misurare testo visibile e risorsa usabile. |

**PR 05, risolvere il tipo richiesto.** Quattro errori EN su sei sono comandi, review PR, build Go, test Kotlin e aggiornamento documentazione. Gli altri due sono agent Go e Vue. In questa fixture tutte le 590 righe di `capabilities.kind` risultano `skill`. Il tipo operativo si ricava da `sources.json` e dalle faccette, come già in `describe` e `compound.build`. Un filtro diretto `WHERE kind='command'` sulla tabella principale escluderebbe i comandi.

- Materializzare in fase di indice una tabella di lookup per ID, nome, tipo originale e origine. Validare coerenza con `sources.json` e mantenere il fallback per indici vecchi. Non modificare la semantica del registro condiviso con MCP. Leggere la mappa una volta per evento.
- In `fsr-coding-taxonomy.cjs` distinguere il tipo chiesto dall'oggetto menzionato. “Explain the command output” non richiede un comando. Gestire la parola Go tramite segnali contestuali come compilatore, vet, goroutine o modulo. `buildMatcher` esclude deliberatamente il semplice “go”. Conservare prove negative sul verbo inglese.
- Se il tipo è univoco e operativo, unire risultati globali e ricerca limitata agli eleggibili. A parità di tecnologia premiare azione e titolo. Sostituire il candidato incompatibile più debole. Non forzare l'iniezione del corpo. Se le evidenze discordano conservare l'ordine originale. Eseguire prima in modalità di confronto senza effetti.
- Provare a parte ampliamenti IT→EN, limite di frequenza `FSR_EXPAND_MAX_DF` e pesi di copertura. Variante per variante eliminare i sinonimi che peggiorano i negativi. Confrontare descrizioni distillate e originali sul medesimo catalogo. Non tradurre in massa l'intero indice. Usare relazioni del grafo solo come criterio secondario, con confronto a grafo spento e nessun caricamento automatico dei vicini.

**Uscita.** Prove mirate in `tests/test_coding_taxonomy.py`, `tests/test_prompt_hook.py` e test Node, incluse collisioni agent/skill/command, tecnologie assenti, citazioni, richieste miste e ordine stabile. Promuovere sullo sviluppo solo se il vantaggio si ripete senza più rumore medio, perdita di casi critici o peggioramento dei negativi. Conservare una configurazione precedente selezionabile.

### 6.1 R03b · Catalogo a cartelle ICM per skill, subagent e comandi

**Decisione.** Integrare la gerarchia nel retrieval esistente subito dopo la selezione per tipo di R03 e prima del lavoro sulle clausole di R04. R00 disegna la struttura, R02 congela l'esperimento, R03b costruisce e misura il catalogo. Mantenere il catalogo navigabile anche se il suo contributo al ranking risultasse nullo. La promozione del segnale di percorso dipende dai test. Budget aggiuntivo di 4–7 giorni persona per il primo ciclo, compresa la verifica del pilota.

**Due usi distinti di ICM.** La mappa di R00 spiega agli sviluppatori come modificare FSR. Il catalogo di R03b organizza le risorse che FSR offre all'utente. Il primo è documentazione di progetto. Il secondo è un insieme versionato di metadati che il processo di indicizzazione può compilare in SQLite. I file di un run ICM non devono entrare nella ricerca delle risorse.

#### 6.1.1 Perché serve una gerarchia esplicita

Verifica aggiuntiva sulla stessa fixture da 590 elementi. In `agent_index.py`, `_skills` guarda i figli diretti di una radice e cerca `SKILL.md`. `_files` scende ricorsivamente tra agent e comandi e unisce con `:` le componenti relative del nome. Un `CONTEXT.md` messo sotto `agents/` potrebbe diventare un falso agent. Spostare un comando può cambiarne il nome e annidare una skill può impedirne la scoperta. `stage` usa invece cartelle piatte con prefissi, mappe di provenienza e nomi di disambiguazione.

Nessuno degli 87 agent e 104 comandi rilevati in questa fixture ha un namespace interno da sottocartelle, prima del prefisso del plugin. La radice delle skill fornisce già il nome. Usare l'albero nativo così com'è aggiungerebbe poco. In `fsr_coding_facets`, 230 risorse hanno una tecnologia, 280 un'attività, **142 entrambe** e 222 nessuna delle due. La mancanza di un tag può essere corretta per una risorsa generica. Evitare classificazioni forzate.

**Caso guida verificato.** Alla richiesta «Use the dedicated installed command to fix Go compile and vet failures.» la funzione `search` propone i resolver Go, Swift e Dart. Limitando la query ai soli comandi, i primi tre diventano `cmd--react-build`, `cmd--go-build` e `cmd--kotlin-build`. Per `cmd--go-build` esiste la faccetta build, manca la tecnologia Go. La regola che ignora il verbo inglese “go” è intenzionale. La directory controllata `golang/build/commands` può fornire evidenza aggiuntiva quando il prompt contiene indizi tecnici. Questo è un caso diagnostico conosciuto. Il miglioramento su casi nuovi resta da misurare.

#### 6.1.2 Struttura fisica proposta e nomi

Radice di progetto `fsr-catalog/` fuori dalle directory native e dagli output di Caronte. Aggiungere un catalogo utente facoltativo solo in una seconda iterazione. Ogni cartella porta un'informazione utile alla selezione. Le directory di contenuto seguono `dominio/tecnologia/attività/tipo/`. I nomi sono brevi, in minuscolo e separati da trattini. Il nome del file esplicita tecnologia, attività e ruolo anche quando lo si apre fuori dal suo percorso.

| Percorso relativo a `fsr-catalog/` | Significato | Risorsa nativa di esempio |
|---|---|---|
| `CONTEXT.md` | Schema, lingue, fonti ammesse, politica dei conflitti | Nessuna |
| `software/golang/CONTEXT.md` | Tecnologia Go, alias “golang”, indizi “go vet” e “goroutine” | Nessuna |
| `software/golang/build/CONTEXT.md` | Compilazione e diagnosi della build, esclusioni per review e test | Nessuna |
| `software/golang/build/commands/go-build.command.md` | Comando di build | `ecc:go-build` |
| `software/golang/build/agents/go-build-resolver.agent.md` | Delega della diagnosi | `ecc:go-build-resolver` |
| `software/golang/test/skills/golang-testing.skill.md` | Istruzioni per test Go | `ecc:golang-testing` |
| `software/golang/test/commands/go-test.command.md` | Comando di test Go | `ecc:go-test` |
| `software/python/review/agents/python-reviewer.agent.md` | Delega della revisione | `ecc:python-reviewer` |
| `software/python/review/commands/python-review.command.md` | Comando di revisione | `ecc:python-review` |

**Una definizione autorevole per risorsa.** Per ECC e altri plugin, conservare nella gerarchia una scheda con riferimento verificato. La definizione completa e le risorse relative restano nel pacchetto nativo. Per definizioni proprie è possibile usare la cartella come archivio primario, ad esempio `software/golang/test/skills/golang-integration-testing/SKILL.md` con eventuali `scripts/` e `references/`. Mantenere `SKILL.md` dove serve al formato, con nome significativo nella cartella e nella scheda indice. Per un agent o comando proprio usare il file descrittivo con suffisso di tipo e metadati espliciti. Un adattatore dedicato produce la disposizione attesa dal client in un ambiente separato. Attivare questa modalità solo dopo prove di scoperta, nomi, permessi, riferimenti relativi e invocazione nel client. La sola presenza nel catalogo non autorizza alcuna esecuzione.

**Scheda di riferimento proposta per `go-build.command.md`**

```yaml
---
schema: 1
id: ecc.command.go-build
mode: reference
source:
  origin: "plugin:ecc"
  kind: command
  name: "ecc:go-build"
aliases:
  it: ["compilazione Go", "correggere errori di compilazione Go"]
  en: ["Go build", "fix Go compile failures"]
---
```

Il compilatore ricava `technology=go`, `activity=build` e `kind=command` dal percorso con un vocabolario condiviso. Il riferimento deve coincidere con il tipo ricavato e risolversi in una sola sorgente abilitata. `cmd--go-build` è la chiave di staging dell'esempio. Non usarla come identità permanente. Se due plugin o due versioni espongono lo stesso nome, distinguere anche ambito, origine e identificatore della sorgente. In caso di ambiguità lasciare la scheda fuori dal ranking e produrre una diagnosi.

**Contratti di directory.** Ogni `CONTEXT.md` può specificare nel front matter campi ammessi come i concetti, gli alias per lingua, le esclusioni e l'ambito. Usare solo campi validati. La prosa è documentazione umana e non viene iniettata né eseguita. La cartella più specifica può restringere gli alias ereditati. Un conflitto fra tipo, definizione originale e percorso richiede revisione. Per una risorsa trasversale assegnare una sede principale e riferimenti secondari per ID. Deduplicare i risultati per identità stabile e impedire cicli. Non fare copie della definizione per aumentare il peso.

#### 6.1.3 Implementazione in tre PR indipendenti

**PR 05a · Inventario e gestione, 1–2 giorni.** Aggiungere `directory_catalog.py` e `schemas/directory-catalog-v1.schema.json`. Partire da `collect_claude` e `collect_codex`. Produrre proposte di scheda da nome, origine e faccette esistenti. Etichettare le proposte automatiche come tali, lasciare gli incerti in una coda esclusa dal ranking. Approvare inizialmente una selezione Go, Kotlin, Python e database con tipi vicini. Non classificare leggendo le risposte attese del benchmark. Definire operazioni di inventario, validazione, anteprima del diff e sincronizzazione. Sono funzioni da implementare. L'aggiornamento di un plugin deve segnalare aggiunte, rimozioni, cambi di firma, riferimenti orfani e rinomine senza sovrascrivere le correzioni dell'utente.

**PR 05b · Compilazione, 1–2 giorni.** Integrare la compilazione in `agent_index.init_index` dopo lo staging e prima della pubblicazione. Conservare separatamente il tipo nativo già recuperato in R03. Aggiungere una tabella `fsr_directory_facets` con identificatore, chiave di staging, percorso logico, dimensione, concetto, provenienza e revisione. Indicizzare la coppia dimensione/concetto e l'identificatore. Conservare i termini testuali in una tabella FTS5 ausiliaria solo se il pilota mostra che servono candidati ulteriori. Evitare di cambiare i pesi di `capability_fts` nel primo esperimento. L'indice base deve rimanere confrontabile.

Includere nella `signature` il percorso relativo normalizzato, il digest dei file e dei contratti antenati, la versione dello schema e del vocabolario. La firma corrente è basata soprattutto su nome, origine e statistiche della definizione. Uno spostamento semantico deve invalidare `--if-stale` anche a contenuto invariato. Invalidare anche le viste distillate e composte che dipendono da questi dati. Ordinamento deterministico, controlli per Unicode, maiuscole/minuscole Windows, link fuori radice, percorsi assoluti, `..`, nomi riservati e dimensioni massime. Per l'archivio proprio verificare anche gli allegati. Consentire al compilatore di leggere solo le radici configurate.

**PR 05c · Recupero e misure, 2–3 giorni.** Aggiungere il modulo proposto `assets/fsr-directory.cjs`, includendolo nel pacchetto e negli installer dei client supportati. Introdurre l'opzione proposta `FSR_DIRECTORY_MODE=off|shadow|apply`, inizialmente `off`. In `shadow` registrare per il laboratorio solo differenze di ID, motivi, tempi e versione. La risposta consegnata deve restare identica alla configurazione di controllo.

1. Conservare `queryTerms`, espansione IT/EN, interpretazione del tipo, tassonomia e filtri correnti. Per ciascuna azione ottenere i candidati globali e le evidenze di percorso da SQLite. Nessuna scansione di cartelle sulle richieste.
2. Nella variante iniziale riordinare i candidati già recuperati. Calcolare separatamente accordo su tecnologia, azione e tipo. Esempio di confronto deterministico, preferire una corrispondenza esplicita su tipo e tecnologia, poi azione, poi rango BM25, quindi ID. A parità di prove mantenere l'ordine originale. Un concetto ripetuto in cartella, file e descrizione conta una volta. Escludere dai punteggi componenti generiche e radici personali.
3. Nella variante estesa, per le sole richieste operative con segnali affidabili, aggiungere al pool fino a cinque candidati di percorso e verificarli con `search(..., {eligible, canonical})`. Unire per ID, conservare il canale globale e sostituire i candidati deboli entro il budget. Non obbligare alla navigazione di un unico ramo. La parola “go” isolata o un testo citato non devono attivare il ramo Golang.
4. Preservare `intentDecision`, `strong`, restrizioni sui corpi e consegna della definizione originale. Non contare gli alias ereditati come termini letterali dell'utente. Con indice assente, datato o incoerente eseguire il percorso precedente e segnalare il motivo nella diagnostica. Per Codex e MCP mantenere il comportamento corrente finché il rispettivo adattatore non è verificato.
5. In R04 ripetere la ricerca per clausola. Per “delega la review Python e trova il comando per la build Go” devono concorrere separatamente `ecc:python-reviewer` ed `ecc:go-build`. Il ramo della prima azione non restringe il secondo.

#### 6.1.4 Come sapere se le cartelle servono davvero

In R02 congelare le classificazioni prima della prova cieca e usare gli stessi casi, sorgenti, permessi e budget per tutti i confronti. Distinguere il beneficio di nuove etichette curate da quello della struttura gerarchica.

| Variante | Cambiamento isolato | Domanda |
|---|---|---|
| D0 | R03, gerarchia spenta | Quanto vale la selezione per tipo da sola? |
| D1 | Identici alias e concetti curati in forma piatta | Quanto vale il lavoro di classificazione? |
| D2 | D1 con contesto ereditato e combinazioni del percorso, solo riordino | Il ramo distingue meglio risorse vicine? |
| D3 | D2 con recupero aggiuntivo dal ramo | Riesce a riportare nel pool risorse assenti? |
| D4 | D2 con percorsi riassegnati tra risorse dello stesso tipo, solo in laboratorio | Il guadagno dipende davvero dal contesto corretto? |

Misurare Recall@1 e @3, copertura a 20, richieste complete, falsi positivi, nomi fuori etichetta, corpi superflui, p95 e dimensione/tempo di costruzione dell'indice. Pubblicare risultati IT ed EN, catalogo intero e sottoinsieme coperto. Se D1 equivale a D2 e D3, mantenere le cartelle come interfaccia di gestione e compilare i metadati piatti. Se D4 ottiene lo stesso vantaggio dei percorsi corretti, verificare contaminazioni e duplicazioni. Prima dell'attivazione scegliere sullo sviluppo una sola variante, confermare sul set separato un vantaggio rispetto a D0 e D1 sulla metrica primaria preregistrata, senza peggiorare rumore, negativi o casi critici. Restano valide le soglie di R02 e R06.

**Criteri da legare ai test Caronte.** Requisito proposto `docs/requisiti/catalogo-gerarchico-risorse.md`. File nuovi proposti `tests/test_directory_catalog.py` e `tests/directory-retrieval.test.cjs`, più integrazioni nei test di indice, installazione e hook.

| ID | Prova di accettazione |
|---|---|
| AC-01 | Nessun cambiamento ai plugin nativi. Con modalità off e shadow, medesimi nomi e contesto consegnato sui 151 casi di riferimento a parità di configurazione R03. |
| AC-02 | Due risorse omonime con origine diversa restano distinte. Una risorsa con due riferimenti compare una volta. Nessun CONTEXT.md diventa strumento. |
| AC-03 | Rinomina di cartella e modifica del contratto padre invalidano la firma. La ricostruzione ripetuta a dati invariati mantiene l'ordine. |
| AC-04 | Riferimenti esterni, percorsi ambigui e conflitti espliciti sono diagnosticati. Nessun dato di un progetto entra nell'indice di un altro. |
| AC-05 | Casi di controllo su Go verbo/linguaggio, review/test, citazioni, due tecnologie, risorsa generica e plugin rimosso. Fallback verificato con tabella mancante. |
| AC-06 | Prova nativa della modalità archivio proprio prima della sua abilitazione. In modalità riferimento il file risolto coincide con la sorgente installata. |

**Recupero.** Impostare la modalità su `off` e riavviare il client, conservando le schede. Ripristinare la generazione precedente se necessario. In R05 pubblicare insieme indice, faccette e mappa della stessa generazione. In R07 documentare separatamente i profili qualificati per gestione, recupero e archivio proprio. Il kit di replay R00 resta invariato per riprodurre la versione 0.4.2.

## 7. R04 · Recuperare più azioni nella stessa richiesta

Riutilizzare il risultato di R03b per ogni azione con lo stesso limite di candidati. Se il segnale di percorso non supera il confronto, proseguire con la classificazione piatta o con R03, conservando il catalogo per la gestione.

Il parser `compoundClauses` riconosce 18/20 composte EN e 19/21 IT del replay, ma `compoundHits` richiede `FSR_COMPOUND_PYTHON` e `compound.sqlite3`. Nel profilo misurato lavora il percorso lessicale, che dispone già di `scopes` e `retrieve`. Separare le azioni è utile solo se per ciascuna si sceglie il candidato giusto.

1. **PR 06.** Unificare la rappresentazione delle clausole per i due percorsi. Conservare testo, tipo opzionale, tecnologia, azione, negazione ed evidenza. Tenere intere le citazioni. Provare “review and test”, due comandi, richieste senza verbi iniziali, “A oppure B”, una sola azione con due tecnologie e un'istruzione negata. Se la divisione non è affidabile, ripiegare sul comportamento singolo.
2. **PR 07.** Generare candidati indipendenti per clausola prima delle soglie globali. Confrontare il primo eleggibile con una selezione congiunta delle coppie tra i primi dieci per lato, massimo 100 combinazioni. Ordinare per gruppi supportati da prove di tipo/azione/tecnologia, poi somma dei ranghi reciproci e infine nome stabile. Penalizzare duplicati e conflitti. Consentire un solo risultato se il secondo è incerto. Riservare le posizioni iniziali alle due azioni prima delle alternative.
3. **PR 08 facoltativa.** Confrontare il medesimo parser con `compound.Router.select/choose`, politiche `taxonomy`, `technology`, `both` e baseline lessicale. Fissare hash del modello e versione del vocabolario. Il processo Python sincrono ha timeout 3.000 ms. Se supera il budget mantenere E5 su richiesta. Valutare un processo persistente solo dopo avere dimostrato vantaggio di qualità, isolamento e gestione dell'arresto. Modello assente, errore, indice obsoleto e timeout devono preservare il fallback locale.
4. **PR 09.** In `bodies` il limite usa la posizione globale `i`. Un agent in testa può consumare una posizione senza produrre un corpo. Confrontare contatore per corpi realmente inseriti, priorità tra clausole e deduplica solo dopo la verifica della porzione visibile. Provare `FSR_BODY_HITS` 0/1/2 e budget totali 4/8/12 kB. Misurare accuratezza e costo insieme.

Conservare la configurazione più semplice che soddisfa R02. Su questo replay servirebbero almeno 16 composte EN e 17 IT complete per superare l'80%, rispettivamente 10 e 13 in più. Sono dimensioni del divario, non previsioni di guadagno.

## 8. R05 · Affidabilità, privacy e learning

**PR 10, indice coerente.** In `agent_index.py`, `stage` rimuove e ricrea la directory delle sorgenti prima della pubblicazione del database. `init_index` prepara `.building`, elimina la directory live e poi usa `os.replace`. Esiste una finestra di incoerenza da riprodurre. Non è stato osservato un incidente.

- Ispirarsi a `distilled_index.update_pointer` e `fsr-index-profile.cjs`. Creare una generazione immutabile con sorgenti, registro, mappa, faccette, firma e indice opzionale. Un writer per progetto/client, directory temporanea univoca, controllo di integrità SQLite e corrispondenza delle definizioni. Pubblicare con sostituzione del solo puntatore, sulla stessa unità. Ogni lettore risolve il puntatore una volta per evento. Conservare generazione precedente e proteggere lettori attivi dalla pulizia.
- Mantenere compatibilità con percorsi legacy e installazioni Caronte. Migrare prima i lettori, poi i writer. Simulare arresto dopo staging, durante commit, prima e dopo cambio puntatore, disco pieno, file bloccato Windows, due writer e lettori concorrenti. Nessun evento può combinare l'indice A con il contenuto B. Ripristinare puntatore precedente e verificare la stessa query e lo stesso corpo.
- Formalizzare come macchina a stati finita `staging → validated → active → retired`. Verificare su interleaving ridotto con due writer e due reader che solo generazioni valide siano pubblicate e nessuna generazione in uso venga rimossa. Conservare modello, limiti e controesempi. Collegare ogni controesempio a test reali del filesystem. Il planner formale del kit non prova queste proprietà applicative.

**PR 11, dati locali.** Proporre `FSR_LEARNING_MODE=off` per nuove installazioni, con migrazione documentata delle preferenze esplicite. Allineare hook, banner, comandi, installer e README. Verificare con stringa sentinella che `reviews.sqlite3`, relativi file ausiliari, log, errori e report non contengano il prompt quando la raccolta è disattivata. Verificare anche `FSR_MODE=suggest` che registra termini in `suggestions.jsonl`. Distinguere tali dati dalla deduplica di sessione. In modalità attiva aggiungere durata configurabile, pulizia verificabile, esportazione depurata e consenso per nuovi usi. Testare database occupato, permessi negati e sessioni parallele. Il recupero deve continuare.

**PR 12, learning controllato.** Separare conteggi “proposto”, “mostrato”, “invocato”, “applicato” e “giudicato utile”, con valore sconosciuto quando l'host non lo espone. Una bassa frequenza può derivare da scarsa domanda. Non eliminare automaticamente risorse. `fsr-learning.cjs`, `learning_agents.py`, `agent_review.py` e `fsr-candidate-shadow.cjs` producono proposte versionate con ragione e diff. Provarle fuori linea su sviluppo e su un periodo successivo disgiunto. Promozione esplicita solo dopo controllo del delta, nessuna contaminazione del test finale. Rollback tramite versione delle schede e rigenerazione dell'indice precedente. Se l'efficacia non è provata, mantenere la revisione manuale.

## 9. R06 · Quanto contesto risparmia davvero FSR?

### 9.1 Tre grandezze da non confondere

| Osservazione | Cosa permette di affermare | Che cosa resta ignoto |
|---|---|---|
| `fsr-agent-listing/hooks/register.ts`, `compact` su `agent_listing_delta`, log `chars_before/after` | Quanto si accorcia quel testo in unità di stringa JavaScript. `builtin` mantiene i nomi KEEP e le eccezioni configurate, `names` raggruppa gli altri per nome. | Token effettivi, altre rappresentazioni dell'host, disponibilità funzionale |
| `/context` e `claude_context.py` | Stima nativa locale, utile per diagnosi della composizione | Consumo effettivo e addebito |
| Contatori di uso del client separati per origine e tipo | Input elaborato dal principale, chiamate dei subagent e costo riportato, quando disponibili | Quota precisa di una singola sezione dentro un prompt aggregato |

Il mod restituisce il testo riscritto e non registra un filtro `agent.offer`. Per progetto gli esclusi dall'elenco restano invocabili per nome. Provarlo sulla versione reale, anche su un agente omesso dal testo. `hide_agents.py` invece scrive regole `Agent(...)` in `permissions.deny`. Un confronto che neghi l'uso degli agent in un solo braccio altera ciò che si può fare. Non utilizzarlo come dimostrazione di efficienza equivalente.

**Correzione della precedente lettura.** Il README riporta 46.200 e 37.400, differenza aritmetica 8.800, circa 19,05%. Mancano qui le tracce appaiate per stabilire origine, cache, perimetro e causa. Non attribuire 8.800 token alle sole descrizioni, non sottrarli dal contatore interno e non sommare una stima del testo rimosso al delta già misurato.

### 9.2 Disegno sperimentale proposto

Usare profili indipendenti, installazioni nuove e riavvio del processo a ogni cambio. Fissare versione client, modello, effort, catalogo, permessi, cwd, istruzioni, plugin, strumenti e revisione. Stessi agent effettivamente disponibili nei quattro bracci. Tenere spenti learning, altre ottimizzazioni Caronte e compattazione automatica durante la sonda breve. Annotare qualsiasi compattazione nei task lunghi.

| Braccio | Elenco | Retrieval | Domanda |
|---|---|---|---|
| L0 | Nativo, installazione con `--no-agent-listing` | `FSR_MODE=off` | Quanto costa il riferimento a parità di installazione? |
| L1 | Mod attivo, `builtin` | off | Quanto varia il solo elenco? |
| L2 | Nativo | `FSR_MODE=inject` | Quanto aggiunge il retrieval a elenco invariato? |
| L3 | Mod attivo, `builtin` | inject | Qual è il saldo dell'integrazione? |

Aggiungere **N**, profilo nativo senza FSR, stesso catalogo esterno e stessi permessi, per misurare anche il costo di installazione. L0 può contenere comandi e agent interni FSR. Inventariarne la differenza rispetto a N. Verificare per ogni braccio che il mod sia realmente attivo o assente, che l'hook produca il testo previsto e che una delega per nome riesca in una sessione di controllo separata. `FSR_MODE=off` da solo non disinstalla il mod. Se il formato dell'allegato cambia e il mod non interviene, segnare incompatibilità. Non contabilizzare benefici ipotetici.

1. **Sonda di attribuzione.** Dieci coppie iniziali in ordine alternato per catalogo, prompt neutro, risposta minima, una richiesta principale verificata, senza tool o deleghe. Ripetere con 0, 20 e tutti gli agent esterni disponibili, mantenendo fisse le skill. Per ogni taglia confrontare L0 e L1 con lo stesso insieme disponibile. Usare anche una descrizione sintetica più lunga a numero di agent costante. Se il delta non segue la dimensione, indagare il percorso dell'host. La sonda a zero controlla l'overhead fisso.
2. **Uso reale.** Pilota appaiato di 30 task per lingua, tre ripetizioni, prima su un sottoinsieme per stimare costo. Includere casi senza strumenti, richieste semplici e composte, sessioni multi-turno, deleghe reali e ripetizioni che esercitano la deduplica. Randomizzare ordine per famiglia e trattare cache fredda e riuso come strati distinti. Dimensionare la conferma in base alla varianza e a un budget approvato. Nessuna chiamata a pagamento è stata effettuata per questo piano.
3. **Telemetria.** Estendere `client_observations.py` e un nuovo adattatore locale per `claude_code.token.usage` e contatore costi. Acquisire delta dei contatori per run, modello, `query_source` e `type`. Separare `main`, `subagent`, `auxiliary` e altre categorie effettive. Non sommare campioni cumulativi. Verificare reset, flush e richieste in background. Gli eventi per richiesta hanno denominazioni dell'origine diverse dai contatori. Non usare dati grezzi dei prompt in telemetria.
4. **Riconciliazione.** `result.usage` nel parser corrente è aggregato. Non sommarlo di nuovo ai contatori. Evitare di trattare `PostToolUse.totalTokens` come totale dell'intero subagent. Se non è disponibile la separazione per origine riportare solo l'aggregato effettivamente coperto, con breakdown nullo. Se manca un campo necessario, risultato indeterminato. Conservare valori negativi del risparmio.
5. **Calcolo.** Per ciascuna origine, input elaborato = `input + cacheRead + cacheCreation` quando i campi sono disgiunti. In stream JSON gli omologhi sono `input_tokens`, `cache_read_input_tokens` e `cache_creation_input_tokens`. Tenere output e costo monetario separati. Esempio, 2.000 input freschi più 8.000 letti da cache sono 10.000 elaborati. Rispetto a 10.000 freschi il risparmio di input elaborato è zero, sebbene il costo possa differire.
6. **Verdetto.** Effetto elenco stimato = media appaiata `main(L0) − main(L1)` nella sonda. Costo incrementale di reiniezione = `main(L3) − main(L1)` su richieste confrontabili. Saldo a parità d'installazione = `main(L0) − main(L3)`. Beneficio di prodotto su task completi = `1 − somma(input_totale_L3) / somma(input_totale_N)`, includendo tutte le origini osservate una sola volta e le stesse attività. Pubblicare anche primo turno, intera sessione, costo per successo, numero di richieste, cache e qualità per braccio.

**Decisione sul 20%.** Obiettivo di efficienza media dell'input totale sui task definiti prima della prova. Non convertirlo in riduzione del costo o del contesto istantaneo. Per affermare “almeno 20%” richiedere limite inferiore dell'intervallo appaiato al 95% ≥20% e qualità accettata. Se la telemetria non consente il confronto, il requisito di efficienza rimane aperto. Nessuna stima sostitutiva. Una release funzionale senza questa promessa richiede una decisione esplicita di perimetro registrata prima di approvarla.

Riferimenti tecnici consultati il 28 dicembre 2026: [descrizioni e contesto dei subagent](https://code.claude.com/docs/en/sub-agents), [contatori e categorie di origine](https://code.claude.com/docs/en/monitoring-usage), [limiti della telemetria Agent](https://code.claude.com/docs/en/hooks), [contabilità della cache](https://platform.claude.com/docs/en/build-with-claude/prompt-caching). Verificare lo schema realmente emesso dalla versione installata.

### 9.3 Latenza

Su Windows e Linux registrare macchina, modalità energetica, versioni, dimensioni del catalogo, stato cache e profilo. Eseguire almeno 1.000 richieste per configurazione di riferimento, da prima dello spawn a stdout completo e uscita, con ID sessione e una serie separata multi-turno. Riportare p50, p95, p99, errori e timeout. Profilare avvio Node, SQLite, lettura ripetuta di `sources.json`, filtri, rendering e contesa del learning. Se il tempo eccede 150 ms ridurre prima le letture duplicate e spostare i calcoli invarianti nell'indicizzazione. Confrontare 100 e 590 risorse come profili supportati, 5.000 come stress test tramite `scripts/benchmark_ingestion.py` e replay dell'hook separato. Nessun errore rapido può migliorare artificialmente il percentile.

## 10. R07 · Accettazione della release e ritorno alla versione precedente

- [ ] **Qualità reale.** Per ogni task fissare una prova indipendente, come test della patch, file atteso o rubriche cieche per review. Confrontare N e L3 a tempo e budget uguali. Contare timeout ed errori come insuccessi. Per “nessuna regressione significativa” proporre non inferiorità con margine di 2 punti percentuali, limite inferiore unilaterale 95% del delta di successo superiore a −2 punti, nessuna nuova perdita critica. Un pilota troppo piccolo è inconcludente. Ripetizioni dello stesso task non sono task indipendenti.
- [ ] **Soglie.** R02 superato separatamente per IT ed EN, p95 ≤150 ms su ciascuna piattaforma supportata, prova del 20% secondo R06 oppure obiettivo formalmente aperto. Se passa solo EN, specificare esattamente il perimetro qualificato. La 1.0 bilingue resta sospesa.
- [ ] **Catalogo ICM.** Verificare AC-01–AC-06 del § 6.1.4 per i profili dichiarati, risultati D0–D4, assenza di modifiche ai plugin, ritorno alla ricerca precedente e compatibilità degli indici. Se il vantaggio della gerarchia rimane incerto conservare la ricerca precedente come predefinita.
- [ ] **Compatibilità.** Provare installazione pulita, aggiornamento da 0.4.2, indice legacy, due repository, percorsi Unicode e spazi, uninstall, reinstall e rollback. Claude e Codex reali in profili separati. Verificare risposta MCP con `scripts/verify_mcp.py` e `scripts/verify_registry_mcp.py`. Per Codex controllare la disponibilità degli asset e i percorsi effettivi, perché `install_agent.py` copia asset aggiuntivi solo per Claude. Non trasferire i risultati Claude a Codex.
- [ ] **CI e versione.** `.github/workflows/version.yml` oggi incrementa la patch su main. Preservare questa regola per i push ordinari, separando la promozione esplicita a 1.0.0. `scripts/bump_patch_version.py` tratta triplette numeriche. Prima di introdurre suffissi RC definire test per il versionamento oppure identificare le candidate con SHA e run CI. Validare il commit finale dopo il bump, allineare pyproject, uv.lock e `__version__`. Taggare esclusivamente lo SHA testato e confrontare digest del pacchetto pubblicabile.
- [ ] **Integrazione di ritorno.** Solo dopo accettazione aprire una PR separata in Caronte per il pin di `fsr-setup.cjs`. Verificare installazione completa, MCP, query ECC, aggiornamento e rollback in un progetto pulito. Se fallisce mantenere il pin precedente. Conservare wheel precedente e snapshot dello stato. Non retrocedere lo schema su dati attivi senza prova di compatibilità.
- [ ] **Decisione firmata dal responsabile.** Salvare SHA, piattaforme, denominatori, differenze per caso, controlli mancanti, evidenze, intervalli, rischi residui e data di revisione. Un risultato sconosciuto resta aperto. Aggiornare README, guida italiana e guida d'avvio inglese con i soli profili provati.

## 11. Avvio pratico con il kit allegato

Il kit è un esempio funzionante della sola fase R00 di replay. Si usa in un clone isolato allo SHA FSR indicato. Non è il manifest dell'intera migrazione. I percorsi temporanei `icm-fsr/` ed `evidenze/` sono volutamente separati dalla futura struttura del progetto. Non eseguire il replay di riferimento sul checkout modificato.

1. Dal documento `docs/experiments/data/retrieval-it-recheck/README.md` seguire solo la preparazione dei quattro clone in `.work/` ai commit indicati. Usare Python 3.13 e Node 24. Non occorre estrarre i vecchi hook né scaricare E5. Estrarre le due directory del kit alla radice del clone di laboratorio.
2. Rendere disponibile il runtime ICM della revisione Caronte indicata. Assicurarsi che `CLAUDE_PROJECT_DIR` punti al laboratorio o sia assente. Controllare i comandi `verify` del manifest. Da Bash eseguire quanto segue, con redirezione UTF-8. Su Windows usare Git Bash o PowerShell moderno con output UTF-8.

```bash
uv sync --frozen --extra dev --extra compound --python 3.13
uv run --no-sync python docs/experiments/data/retrieval-it-recheck/00_baseline/build.py --extended
node .claude/routing/icm.cjs status icm-fsr/run.json
node .claude/routing/icm.cjs gate icm-fsr/run.json 01_replay
mkdir -p icm-fsr/01_replay/output
node icm-fsr/FSR-replay-v1.cjs --process > icm-fsr/01_replay/output/replay.json
node .claude/routing/icm.cjs check icm-fsr/run.json 01_replay
node .claude/routing/icm.cjs status icm-fsr/run.json
```

3. Atteso `pass` se i dati corrispondono. Il controllo confronta commit, conteggi, gruppi, ordine dei candidati base e decisioni. Non confronta millisecondi o byte dipendenti dai percorsi. Conservare il riferimento originale. Se cambia una predizione fermarsi e verificare indice, versione e risoluzione dei file.
4. **Validazione già eseguita.** Due esecuzioni su Linux, seconda in clone isolato con copia dell'indice ricostruito e runtime di routing Caronte. `gate` pronto con avviso `FV_Z3_MISSING` in osservazione. `check` superato. Alterazione intenzionale di un conteggio nella copia, stato obsoleto e check fallito. Ripristino del risultato e nuovo pass. Nessuna attestazione di installazione completa Caronte, isolamento OS, Windows, Z3/TLA+, sessione reale Claude/Codex o risparmio di token. Il kit non contiene ricevute riciclabili.

**Primo punto di arresto.** Una volta versionati inventario, contratti, requisiti e CI di caratterizzazione, verificare che il comportamento base sia ancora identico. Solo a quel punto aprire la prima PR di retrieval. Se il progetto cambia durante l'adozione, isolare il delta e rigenerare un riferimento separato, mantenendo intatto quello della 0.4.2.

