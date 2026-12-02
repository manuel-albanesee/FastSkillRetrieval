# Selezione per tecnologia nelle richieste composte

Esperimento sul catalogo locale da 590 elementi al commit 639979e. I tre run ICM precedenti sono stati ricontrollati. Le due verifiche finali di consegna che risultavano obsolete sono state rieseguite con esito positivo. La nuova fase evaluate ha verificato il numero di predizioni e la composizione del set. Il programma controlla che i 20 prompt siano nuovi rispetto agli archivi e riproduce entrambe le baseline sui 24 casi precedenti.

Per ogni azione esplicita, cercare tra i primi 10 nomi BM25 del tipo e i primi 8 e5 del tipo una tecnologia condivisa con il testo della clausola. Scegliere la somma minima delle posizioni. Le otto posizioni e5 sono ricavate dai primi 35 risultati globali. In assenza di accordo usare il selettore conservativo. Mantenere la politica precedente per richieste che il parser non divide. Il riconoscimento usa una lista finita di tecnologie e alias. Un termine ambiguo come Go o una frase che nomina più linguaggi può portare alla scelta sbagliata.

| Campione multi-tool | Conservativa | Soglia rilassata | Tecnologia |
|---|---:|---:|---:|
| Nuovo IT, richieste complete | 1/6 | 2/6 | 3/6 |
| Nuovo EN, richieste complete | 1/6 | 4/6 | 4/6 |
| Nuovo IT + EN, gruppi recuperati | 10/24 | 16/24 | 16/24 |
| Replay IT, richieste complete | 2/7 | 2/7 | 4/7 |
| Replay EN, richieste complete | 2/7 | 5/7 | 5/7 |

Nell'intero set nuovo i nomi fuori etichetta sono rispettivamente 16, 12 e 10. Tutte le varianti si astengono sui sei negativi e mancano entrambi i positivi singoli. Nel controllo supplementare di tutte le 17 richieste su cui il parser del precedente esperimento compound aveva tentato una divisione, la variante tecnologica guadagna nove richieste complete e non ne perde rispetto alla conservativa. Le altre richieste seguono per costruzione la politica originale. Questi replay erano già osservati. La nuova conferma è sintetica, piccola, con numerose tecnologie esplicite e frasi che seguono la grammatica del router. La regola è una candidata per un pilota.

Dopo aver preparato il precedente esperimento selection-agreement, dalla radice eseguire:

```bash
exp=docs/experiments/data/technology-agreement
OPENBLAS_NUM_THREADS=1 .venv/bin/python "$exp/run.py"
OPENBLAS_NUM_THREADS=1 .venv/bin/python "$exp/regressions.py"
```

Per una validazione indipendente, usare richieste reali con coppie vicine dello stesso linguaggio (review, test, build), più tecnologie nella stessa azione, richieste implicite e strumenti con nomi generici. Annotare alternative accettabili e azioni prima di produrre le graduatorie.

## Confronto delle quattro implementazioni nell’hook

Il selettore usa i tipi effettivi del catalogo. Costruendo l’indice ausiliario assegna tag di tecnologia e azione a partire dal titolo, ripiegando sulla descrizione per la dimensione mancante. Il vocabolario bilingue iniziale copre review, build, test, cache, migration e deploy. Con la politica combinata ha precedenza la corrispondenza tipo–azione–tecnologia sostenuta da almeno una graduatoria; seguono accordo lessicale/semantico sulla tecnologia e ripiego conservativo. Per prompt indivisibili si usa l’hook distribuito. Questa differenza di fallback spiega perché i totali storici del prototipo possono differire.

| Richieste con entrambi gli strumenti | Conservativa | Tecnologia | Tassonomia | Combinata |
|---|---:|---:|---:|---:|
| 12 composte precedenti | 2 | 7 | 8 | 9 |
| 12 composte nuove | 0 | 6 | 9 | 10 |

Il set nuovo contiene anche quattro negativi. Tre attivano suggerimenti in tutte le configurazioni. La copertura dei 24 gruppi richiesti passa da 16 con tecnologia a 19 con tassonomia e 21 con entrambe; il rumore sui 16 prompt è rispettivamente 21, 16 e 12 nomi fuori etichetta. Casi sintetici con tecnologie esplicite; esclusa qualsiasi stima del guadagno su traffico reale. Il confronto usa il parser reale, il selettore installabile e il ranking originale per il fallback. Per riprodurre, costruire l'indice ausiliario come nel README principale e passare il percorso della directory indice a compare.py.
