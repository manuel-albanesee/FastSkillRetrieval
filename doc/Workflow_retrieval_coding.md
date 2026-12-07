# Workflow di retrieval per il coding

## Indicizzazione

FSR trova skill, subagent e comandi di Claude Code e pubblica il catalogo nell’indice SQLite FTS5. Nello stesso database registra le etichette di tecnologia e attività, con il tipo della risorsa e la provenienza dell’etichetta. Legge il nome e la parte iniziale della descrizione originale. Quando usa un indice distillato, le schede valide di skill e agent possono completare una dimensione mancante con i criteri positivi di utilizzo.

Il vocabolario locale usa [GitHub Linguist](https://github.com/github-linguist/linguist/blob/main/lib/linguist/languages.yml) per linguaggi e alias, [GitHub Topics](https://github.com/github/explore) per framework e strumenti, e [SWEBOK](https://www.computer.org/education/bodies-of-knowledge/software-engineering) come riferimento per la mappatura locale delle attività IT/EN. Le revisioni delle fonti sono registrate nel vocabolario distribuito. L’hook confronta la sua impronta con quella dell’indice prima di usare le etichette.

## Dal prompt a Claude Code

```mermaid
flowchart TD
    prompt["Prompt in Claude Code"] --> idx["Apri l’indice base o distillato"]
    idx --> compound{"Il percorso E5 opzionale trova tutti i risultati?"}
    compound -->|"Sì"| hits["Candidati ordinati"]
    compound -->|"No"| scope{"Tassonomia attiva e richiesta riconoscibile?"}
    scope -->|"No"| global["BM25 sul catalogo intero"]
    scope -->|"Sì"| filter["Per ogni clausola seleziona per attività, tecnologia e tipo se richiesto"]
    filter --> ranked["BM25 sui candidati ammessi"]
    ranked --> covered{"Ogni clausola ha almeno un risultato?"}
    covered -->|"No"| global
    covered -->|"Sì"| merge["Dai precedenza al primo risultato di ogni clausola"]
    merge --> hits
    global --> hits
    hits --> intent{"Il filtro d’intento blocca la consegna?"}
    intent -->|"Sì"| abstain["Nessun contesto FSR consegnato"]
    intent -->|"No"| render["Consegna nomi e istruzioni entro i limiti dell’hook"]
    abstain --> learning["Registra l’esito se la raccolta è attiva"]
    render --> learning
```

La ricerca per clausola riconosce al massimo due parti con un’attività e tecnologie esplicite. Un nome o una descrizione coerenti costituiscono l’evidenza di indicizzazione. Il pre-filtro richiede almeno un riscontro nel nome della risorsa. Una richiesta ambigua, un indice privo di etichette compatibili o una clausola priva di risultati fanno ripartire la ricerca sull’intero prompt. Il tetto attuale della lista e i limiti di iniezione si applicano anche al percorso con tassonomia.

## Attivazione sperimentale

Installa l’hook aggiornato con `uv run fastskillretrieval install --agent claude --no-index` ed esegui `/fsr-init-index` nella directory del progetto per ricostruire l’indice base. L’eventuale indice distillato del progetto si ricostruisce con `fastskillretrieval init-index --agent claude --project . --distilled --if-stale`.

Prima di aprire Claude Code, imposta la variabile nella sessione PowerShell.

```powershell
$env:FSR_CODING_TAXONOMY = '1'
claude
```

La funzione è opt-in. Su un indice precedente, FSR usa la ricerca ordinaria fino alla ricostruzione. Con la raccolta attiva, il dossier registra il campo `coding_taxonomy` con esito del routing e clausole, quando valutate. Il campo serve alla diagnosi e viene escluso dal dossier presentato al revisore.
