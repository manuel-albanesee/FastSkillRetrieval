# Selezione bilingue di skill, agent e comandi

Esperimento offline sul commit `c56c0b4` e sul catalogo da 590 elementi. Il controllo principale è `fields-typed-type-only12`, la configurazione sperimentale raccomandata nel [run precedente](../retrieval-combinations/README.md). L'hook distribuito ha una riga di controllo separata. I casi IT ed EN delle nuove conferme sono sintetici. Le prove misurano i nomi selezionati prima della risposta del client.

## Selezione per accordo BM25 ed e5

Abbiamo confrontato 36 variazioni e un controllo su nove suite già osservate (324 + 53 righe). Per ogni suite, i conteggi di richieste complete e primi risultati corretti dovevano essere almeno pari al controllo. Negativi attivati e nomi fuori etichetta non dovevano aumentare. Tra le politiche ammissibili abbiamo privilegiato nell'ordine completezza, primo risultato, rumore e falsi positivi. La suite agent storica considera i primi tre agent, come il suo evaluator originale. Il file `screen-results.tsv` registra tutti i confronti.

Il vincitore `promote/5/3` interviene su una lista già attiva. Cerca un nome nei primi cinque di BM25 strutturato con punteggio almeno 12 e nei primi tre e5 su scheda compatta. Un tipo esplicito restringe le due graduatorie. Per e5 si filtrano i primi 35 risultati globali. Tra più candidati condivisi vince la somma minore delle posizioni. Il candidato sale al primo posto e il numero di nomi mostrati resta costante. Il filtro per trasformazioni testuali continua ad avere precedenza.

| Misura | Controllo precedente | Con accordo |
|---|---:|---:|
| Replay IT, primo risultato corretto | 18/47 | 25/47 |
| Replay IT, richieste complete | 25/47 | 27/47 |
| Replay IT, negativi attivati | 3/34 | 3/34 |
| Nuova conferma IT, complete | 9/14 | 10/14 |
| Nuova conferma EN, complete | 8/10 | 8/10 |
| Nuova conferma IT + EN, primo risultato corretto | 16/24 | 17/24 |
| Nuova conferma IT + EN, nomi fuori etichetta | 35 | 34 |
| Nuova conferma IT + EN, negativi attivati | 5/14 | 5/14 |

I 38 casi della conferma primaria sono stati congelati prima dello screening. L'hook distribuito raggiunge 16/24 richieste complete, 12/24 primi risultati corretti, 66 nomi fuori etichetta e 7/14 negativi attivati sullo stesso insieme. Il recupero di `redis-patterns` spiega l'intero guadagno incrementale di completezza sui casi nuovi rispetto al controllo precedente.

## Richieste con più strumenti

La seconda prova separa due azioni esplicite di tipi differenti e cerca un candidato per clausola. Se una clausola resta senza candidato, il prototipo riutilizza la lista dell'intera richiesta. Per ogni clausola cerca accordo fra i primi cinque BM25 sopra soglia e i primi tre e5 del tipo. In assenza di accordo usa il primo BM25 sopra soglia. Il parser riconosce un insieme finito di verbi e congiunzioni IT/EN. Esclude i prompt con le virgolette riconosciute e le trasformazioni testuali identificate dal filtro.

Nel primo test mirato da 24 casi (12 multi, 6 singoli, 6 negativi), le richieste multi con entrambi gli strumenti passano da 2/12 a 4/12, con un caso guadagnato in ciascuna lingua. Tutti i 12 controlli singoli e negativi conservano la stessa lista. Nei 12 prompt multi ciascuno dei 24 strumenti attesi è presente nei primi 20 BM25 della propria clausola. Dieci sono esclusi dal requisito «primi cinque e punteggio almeno 12». Otto clausole non hanno alcun candidato nei primi cinque sopra soglia. La diagnosi riguarda questo campione mirato.

La terza prova ammette un candidato sotto soglia solo se compare nei primi cinque BM25 e nei primi tre e5 del tipo. In assenza di accordo mantiene il ripiego precedente. La prova finale usa altri 24 casi (14 multi, 4 singoli, 6 negativi), incluse quattro richieste multi formulate senza i verbi iniziali riconosciuti. Lo screening precedente non comprendeva questi prompt.

| Richieste complete o metrica | Richiesta intera con accordo | Clausole con soglia 12 | Clausole con soglia rilassata su accordo |
|---|---:|---:|---:|
| Multi IT completi | 1/7 | 2/7 | 2/7 |
| Multi EN completi | 1/7 | 2/7 | 5/7 |
| Strumenti attesi recuperati nei multi IT + EN | 10/28 | 12/28 | 19/28 |
| Tutti i positivi IT, primo risultato corretto | 4/9 | 6/9 | 5/9 |
| Tutti i positivi EN, primo risultato corretto | 4/9 | 4/9 | 7/9 |
| Nomi fuori etichetta sull'intero set | 34 | 30 | 21 |
| Negativi attivati | 4/6 | 4/6 | 4/6 |

Nel replay il rilassamento perde una richiesta IT già completa su revisione PostgreSQL e migrazione. Propone un revisore C# al posto di `agent--database-reviewer`. Perde anche il revisore Python nel caso Docker + Python del primo test mirato. Nella verifica finale il recupero del comando Flutter si accompagna alla perdita del revisore Flutter.

**Decisione.** Per un pilota bilingue userei il routing per tipo, il filtro testuale e la promozione per accordo quando e5 è già disponibile. Per due azioni esplicite manterrei la soglia conservativa. Il rilassamento è un candidato per la ricerca su richiesta. Il costo end-to-end delle nuove politiche e l'utilizzo dei suggerimenti da parte del client restano da misurare. I dati precedenti collocano il solo encoding e5 caldo al p95 di circa 9 ms. Il benchmark con e5 ha usato il modello quantizzato locale e i vettori del catalogo precalcolati.

## Riproduzione

Dalla radice del repository preparare il catalogo esteso, gli output lessicali e i vettori e5 del [run precedente](../retrieval-combinations/README.md), incluse le metriche dei due stadi per verificare la parità del controllo. Gli script controllano gli hash dei tre set di conferma. La fase finale ripete il controllo della variante conservativa per ogni richiesta di replay sulla quale il parser ha tentato una divisione.

```bash
export OPENBLAS_NUM_THREADS=1
exp=docs/experiments/data/selection-agreement
.venv/bin/python "$exp/experiment.py" screen
.venv/bin/python "$exp/experiment.py" confirm
.venv/bin/python "$exp/compound.py"
.venv/bin/python "$exp/threshold.py"
```

Le quattro fasi del run ICM `selection-agreement-001` sono state verificate localmente. I file dei risultati JSON riportano metriche e risultati per prompt delle conferme. Il campo `replayChanges` della fase finale contiene le sole liste modificate rispetto alla scomposizione conservativa. Il rumore conta i nomi fuori dalle alternative annotate, anche quando una richiesta positiva è parzialmente soddisfatta.

Un riferimento per distinguere il ranking di uno strumento dalla copertura di più strumenti è [ToolRerank (2024)](https://arxiv.org/abs/2403.06551).
