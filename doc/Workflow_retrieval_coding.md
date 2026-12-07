# Workflow di retrieval per il coding

## Indicizzazione

FSR trova skill, subagent e comandi di Claude Code e pubblica il catalogo nell’indice SQLite FTS5. Nello stesso database registra le etichette di tecnologia e attività, con il tipo della risorsa e la provenienza dell’etichetta. Legge il nome e la parte iniziale della descrizione originale. Quando usa un indice distillato, le schede valide di skill e agent possono completare una dimensione mancante con i criteri positivi di utilizzo.

Il vocabolario locale usa [GitHub Linguist](https://github.com/github-linguist/linguist/blob/main/lib/linguist/languages.yml) per linguaggi e alias, [GitHub Topics](https://github.com/github/explore) per framework e strumenti, e [SWEBOK](https://www.computer.org/education/bodies-of-knowledge/software-engineering) come riferimento per la mappatura locale delle attività IT/EN. Le revisioni delle fonti sono registrate nel vocabolario distribuito. L’hook confronta la sua impronta con quella dell’indice prima di usare le etichette.

## Dal prompt a Claude Code

```mermaid
flowchart TD
    prompt["Prompt in Claude Code"] --> idx["Apri l’indice base o distillato"]
    idx --> compound{"E5 disponibile e richiesta composta riconosciuta?"}
    compound -->|"Sì"| hybrid["BM25 ed E5 per clausola, con pre-filtro se impostato su all"]
    hybrid --> paired{"Il percorso ibrido restituisce i due risultati?"}
    paired -->|"Sì"| hits["Candidati ordinati"]
    paired -->|"No"| scope{"Tassonomia attiva e richiesta riconoscibile?"}
    compound -->|"No"| scope
    scope -->|"No"| global["BM25 sul catalogo intero"]
    scope -->|"Sì"| filter["Per ogni clausola seleziona per attività, tecnologia e tipo se richiesto"]
    filter --> ranked["BM25 sui candidati ammessi"]
    ranked --> covered{"Ogni clausola ha almeno un risultato?"}
    covered -->|"No"| global
    covered -->|"Sì"| merge["Dai precedenza al primo risultato di ogni clausola"]
    merge --> hits
    global --> partial{"Una tecnologia senza attività e fallback attivo?"}
    partial -->|"Sì"| both["Unisci BM25 globale e BM25 per tecnologia"]
    both --> guard["Ammetti i generici con evidenza lessicale forte"]
    guard --> hits
    partial -->|"No"| hits
    hits --> intent{"Il filtro d’intento blocca la consegna?"}
    intent -->|"Sì"| abstain["Nessun contesto FSR consegnato"]
    intent -->|"No"| render["Consegna nomi e aggiungi le istruzioni quando abilitate"]
    abstain --> learning["Registra l’esito se la raccolta è attiva"]
    render --> learning
```

La ricerca per clausola riconosce al massimo due parti con un’attività e tecnologie esplicite. Un nome o una descrizione coerenti costituiscono l’evidenza di indicizzazione. Il pre-filtro richiede almeno un riscontro nel nome della risorsa. Una richiesta ambigua, un indice privo di etichette compatibili o una clausola priva di risultati fanno ripartire la ricerca sull’intero prompt. Il tetto attuale della lista e i limiti di iniezione si applicano anche al percorso con tassonomia.

## Comportamento predefinito in Claude Code

Aggiorna l’hook con `uv run fastskillretrieval install --agent claude --no-index` ed esegui `/fsr-init-index` nella directory del progetto per ricostruire l’indice base. L’eventuale indice distillato del progetto si ricostruisce con `fastskillretrieval init-index --agent claude --project . --distilled --if-stale`.

La tassonomia è attiva per la ricerca lessicale. Se FSR riconosce una sola tecnologia ma nessuna attività, il fallback propone i riferimenti alle risorse selezionate senza caricare automaticamente il corpo di skill e comandi. Gli agenti mantengono le descrizioni. Quando riconosce anche l’attività, FSR usa le soglie ordinarie per consegnare il corpo.

Su un indice precedente, FSR usa la ricerca ordinaria fino alla ricostruzione. Con la raccolta attiva, il dossier registra il campo `coding_taxonomy`. Le informazioni diagnostiche sono escluse dal dossier presentato al revisore.

Imposta `FSR_CODING_TAXONOMY=all` per estendere lo stesso vocabolario al percorso composto con E5, se configurato. Per ciascuna clausola riconosciuta, la restrizione si applica prima della selezione dei migliori risultati sia in BM25 sia in E5. Se la clausola ha etichette insufficienti o il selettore scarta i risultati filtrati, si usa il ranking ibrido ordinario per quella clausola. Un vecchio worker E5 continua a restituire i risultati ordinari.

## Provare il fallback in Claude Code

Dal checkout di questo branch, in PowerShell, esegui le due prove in sequenza. Il progetto indicato da `--project` fornisce il catalogo. Claude lavora in una directory temporanea, con il solo hook locale del pilot e gli strumenti di esecuzione disattivati. L'indice e le ricevute delle sessioni si trovano sotto `--state` nella sottocartella `fsr-fallback`. Serve una CLI `claude` autenticata.

```powershell
uv sync --frozen
uv run python scripts/pilot_coding_fallback.py --project C:\B --state C:\fp --mode shadow
uv run python scripts/pilot_coding_fallback.py --project C:\B --state C:\fp --mode apply
```

Ogni comando avvia una sessione nuova con il prompt «Verifica che lo schema Prisma sia scritto bene». Per cambiare richiesta, passa lo stesso `--prompt "…"` a entrambe le prove. Il programma stampa il responso di Claude e la ricevuta dell’hook. Confronta `coding_taxonomy.partial.shadow` della prima prova con `shown_candidates` e `delivery` della seconda. La previsione contiene l’ordine dei nomi, i corpi visibili e i byte. Se manca `partial`, la richiesta ha seguito un altro percorso oppure l’indice non dispone delle etichette compatibili. Il risultato dipende dal catalogo locale. Questa prova misura la consegna dell’hook.

| Impostazione | Effetto |
|---|---|
| `FSR_CODING_TAXONOMY=0` | Disattiva la tassonomia. |
| `FSR_CODING_FALLBACK=names` | Impostazione predefinita. Consegna i riferimenti alle risorse quando FSR riconosce una sola tecnologia e nessuna attività. |
| `FSR_CODING_FALLBACK=off` | Usa il fallback lessicale ordinario, mantenendo la tassonomia per le richieste con attività riconosciuta. |
| `FSR_CODING_FALLBACK=apply` | Riproduce il pilot con il corpo abilitato entro le soglie ordinarie. |
| `FSR_CODING_FALLBACK=shadow` | Mantiene il fallback ordinario e registra la previsione di `apply` quando la raccolta è attiva. |

FSR cerca anche nel gruppo con la tecnologia riconosciuta prima di tagliare la lista. I risultati associati alla tecnologia hanno precedenza. I candidati generici richiedono un termine letterale e una copertura lessicale forte. In modalità `apply`, il corpo richiede anche la tecnologia nel nome oppure l’idoneità acquisita nelle posizioni originali.

## Confronto offline con E5 disponibile

Il replay ha usato lo stesso indice da 590 risorse, lo stesso modello E5 e gli stessi limiti. I tre set IT/EN delle richieste composte contengono 32 richieste con due risorse attese e 16 prompt di controllo.

| Metrica sui tre set | Nuovo pre-filtro spento | Solo percorso lessicale (`1`) | Lessicale e ibrido (`all`) |
|---|---:|---:|---:|
| Richieste composte complete | 19/32 | 21/32 | 21/32 |
| Suggerimenti attesi | 44 | 47 | 46 |
| Suggerimenti fuori etichetta | 39 | 32 | 32 |

In tutte le configurazioni, il selettore ibrido ha mantenuto la politica `both`, che combina i propri segnali di tecnologia e attività. Nel replay italiano da 81 prompt E5 non è entrato nel percorso di ricerca. `1` e `all` hanno consegnato la stessa lista per ogni prompt. I replay misurano il retrieval e la consegna dell’hook. La riuscita dei compiti nelle sessioni Claude Code resta da verificare.
