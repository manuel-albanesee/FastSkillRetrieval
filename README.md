# FastSkillRetrieval

**Trova skill, subagent e comandi installati a partire da quello che vuoi fare.** Scrivi in italiano o in inglese. FastSkillRetrieval (FSR) cerca nel catalogo locale e aggiunge al contesto di Claude Code le risorse pertinenti prima che il modello risponda.

[Installazione](#installazione) · [Come funziona](#come-funziona) · [Novità e ritorno](#novità-rispetto-alla-042) · [Learning](#learning) · [Benchmark](#benchmark) · [Codex e MCP](#codex-e-mcp) · [Guida tecnica](doc/Guida_IT.md)

> «Controlla se posso usare il menu Angular solo con la tastiera e se il focus torna sul pulsante quando lo chiudo.»

Nel tuo catalogo potresti avere una skill descritta in inglese come *keyboard navigation and focus management* e un subagent specializzato in Angular. Anche se hai dimenticato come si chiamano, FSR può recuperare entrambi. Se la corrispondenza è forte, Claude riceve le istruzioni della skill e una breve descrizione del subagent. **La decisione di delegare resta a Claude.**

FSR è pensato per cataloghi grandi: può cercare anche tra le descrizioni che non sono presenti nel contesto della sessione. Puoi quindi tenere a disposizione centinaia di risorse e richiamare quelle utili per la singola richiesta.

## Installazione

Servono Git, [uv](https://docs.astral.sh/uv/), **Python 3.13.x**, **Node.js 22.16 o successivo della serie 22, oppure 24 o successivo** e Claude Code. La ricerca di base usa SQLite FTS5 e funziona senza scaricare un modello di embedding.

### 1. Installa FSR dal terminale

```sh
git clone https://github.com/manuel-albanesee/FastSkillRetrieval.git
cd FastSkillRetrieval
uv sync --frozen --python 3.13
uv run fastskillretrieval install --agent claude
```

L’installer registra l’hook in `~/.claude/settings.json`, aggiunge i comandi slash e costruisce il primo indice. Per mantenere l’elenco completo dei subagent nel contesto iniziale, aggiungi `--no-agent-listing` al comando di installazione.

> [!NOTE]
> **La raccolta dei dati per il learning è disattivata per impostazione predefinita.** Senza una tua scelta FSR non salva prompt né risposte. Per attivarla vedi [Dati raccolti](#dati-raccolti). Se aggiorni da una versione precedente e usavi il learning senza aver impostato `FSR_LEARNING_MODE`, ora devi impostarla. I dati già raccolti restano sul disco.

### 2. Indicizza il progetto

Apri una nuova sessione di Claude Code **nella cartella del progetto su cui lavori**. Nella chat esegui `/fsr-init-index` per includere anche le risorse del progetto. Ripeti il comando quando aggiungi o aggiorni skill, subagent o plugin, e quando cambi progetto: le risorse del progetto indicizzato restano visibili solo al suo interno.

Controlla il numero di risorse indicizzate. Se ti aspetti centinaia di voci e ne trovi poche, verifica che il plugin sia attivo nel progetto e che FSR ne abbia rilevato le definizioni. Una risorsa assente dall’indice rimane fuori da ogni ricerca.

### 3. Prova con una risorsa che conosci

Scegli una skill installata e descrivi un compito che rientra nel suo campo d’uso, senza citarne il nome. Per esempio, se hai una skill per i test Angular, prova con *«Scrivi un test unitario per questo componente Angular»*. Se vuoi verificare esattamente quali istruzioni ha ricevuto Claude, puoi attivare la raccolta ed esaminare il caso con [la revisione manuale](#learning).

## Come funziona

FSR separa la costruzione del catalogo dalla ricerca che avviene a ogni prompt. L’indicizzazione legge le definizioni dell’utente, del progetto e dei plugin rilevati. L’hook `UserPromptSubmit` consulta l’indice già pronto.

| Richiesta di esempio | Comportamento atteso in Claude Code |
| --- | --- |
| «Scrivi test unitari per questo componente Angular» | FSR riconosce attività e tecnologia. Una corrispondenza forte può portare nel contesto le istruzioni della skill. |
| «Sto lavorando in Angular» | Se individua solo la tecnologia, FSR può suggerire nomi senza caricare il corpo di skill e comandi. |
| «Chiedi a un subagent di rivedere questa query SQL» | FSR può proporre un subagent con nome e descrizione breve. Claude decide se invocarlo. |
| «Riscrivi questa frase in tono più formale» | Il filtro d’intento può lasciare il prompt senza suggerimenti. |

<details>
<summary><strong>Come vengono scelti i risultati</strong></summary>

1. Il glossario italiano–inglese amplia i termini della richiesta. La tassonomia identifica tecnologie e attività, per esempio Angular e test.
2. SQLite FTS5 ordina i candidati con BM25, dando più peso alle descrizioni che agli alias. Se la ricerca per attività e tecnologia lascia una parte della richiesta senza risultati, FSR riprova sull’intero catalogo.
3. Una seconda ricerca dedicata ai subagent può recuperare candidati esclusi dalla graduatoria generale.
4. Il filtro d’intento valuta se servono strumenti specializzati. Se la richiesta supera il filtro, FSR seleziona nomi, descrizioni e istruzioni entro un limite di testo, evitando ripetizioni nella sessione.

Negazioni, richieste implicite e nomi ambigui possono produrre errori. Il [flusso di ricerca completo](doc/Workflow_retrieval_coding.md) descrive i percorsi alternativi e le opzioni di configurazione.

</details>

## Novità rispetto alla 0.4.2

Le opzioni sono variabili d'ambiente: impostale nel terminale da cui avvii il client.

| Novità | Predefinito | Per tornare al comportamento precedente |
| --- | --- | --- |
| Il tipo di risorsa chiesto (skill, subagent, comando) va per primo | attivo | `FSR_TYPE_MODE=off` e `FSR_EXPAND=base` |
| I termini tradotti troppo frequenti nel catalogo non si usano | attivo | `FSR_EXPAND=base` |
| Con due azioni nella stessa richiesta, una risorsa per ciascuna | attivo | `FSR_CLAUSE_MODE=off` |
| Catalogo a cartelle nella ricerca (solo Claude Code) | spento | resta spento; `FSR_DIRECTORY_MODE=apply` lo attiva |
| Raccolta dei dati di learning, ora con scadenza, esportazione e cancellazione | spenta | `FSR_LEARNING_MODE=collect` |
| L'indice si pubblica tutto in una volta in `~/.fsr/g/<client>/`, con una copia nei percorsi di prima | attivo | non si spegne; `rollback-index` torna all'indice precedente |
| `FSR_BODY_HITS` conta i testi scritti, non le posizioni | attivo | nessuna opzione |

`uv run fastskillretrieval rollback-index --agent claude` (o `codex`) ripubblica l'indice precedente. Subito dopo il primo aggiornamento dalla 0.4.2 non c'è ancora un indice precedente.

Serve Node.js 22.16 o successivo nella serie 22, oppure 24 o successivo. Per reinstallare la 0.4.2 segui [Tornare alla versione precedente](docs/icm/release/promozione.md#tornare-alla-versione-precedente).

### Cosa è stato provato

- Installazione, aggiornamento dalla 0.4.2, ritorno, percorsi con spazi e caratteri Unicode e disinstallazione: in cartelle temporanee su Linux, per Claude Code e Codex, eseguendo gli hook con Node. **Nessuna sessione reale** dei due client con questa versione.
- Server MCP: `scripts/verify_mcp.py` e `scripts/verify_registry_mcp.py`, su Linux.
- Windows: affidato alla CI, da confermare per questa versione.
- L'indice è uno per client, non per progetto. Le risorse che esistono solo per il progetto indicizzato (le sue, e i plugin installati o abilitati solo lì) non vengono proposte fuori dalla sua cartella. Le risorse di un altro progetto compaiono solo dopo `/fsr-init-index` in quel progetto, che sostituisce l'indice precedente. Per tenere pronti entrambi avvia il client con un `FSR_HOME` diverso per progetto (vale anche per `init-index`). Un indice costruito prima di questa correzione va ricostruito.

Stato completo: [R07](docs/validation/r07-stato.md).

## Learning

Quando un suggerimento manca o sembra fuori tema, la revisione permette di distinguere tre casi. La risorsa potrebbe essere assente dai risultati, essere stata esclusa dal filtro oppure essere arrivata a Claude senza essere utilizzata.

La revisione funziona solo sui casi raccolti dopo che hai attivato la raccolta. Imposta la variabile nella stessa finestra da cui avvii Claude Code.

| Terminale | Comando |
| --- | --- |
| PowerShell | `$env:FSR_LEARNING_MODE = "collect"` |
| Bash o Zsh | `export FSR_LEARNING_MODE=collect` |

| Comando in Claude Code | Quando usarlo |
| --- | --- |
| `/fsr-learn-manual` | Vuoi esaminare i casi della chat e confermare quali risorse sarebbero state utili. Puoi riprendere anche i giudizi automatici incerti. |
| `/fsr-learn-auto` | Vuoi affidare a un subagent la valutazione dei casi della sessione. I giudizi restano disponibili per analisi successive. |

**Al primo avvio**, entrambi i comandi preparano schede sintetiche per l’intero catalogo attivo prima di rivedere i casi. Con cataloghi grandi questa fase può richiedere tempo e consumare token. Claude riceve le definizioni da sintetizzare e i dati dei casi da esaminare.

Le schede restano in `.fsr/distilled/` nella radice del progetto. Se interrompi il processo, ripeti il comando per riprendere il lavoro. FSR riusa le schede valide e rigenera quelle mancanti o modificate. I giudizi raccolti servono alle valutazioni offline. Il ranking della sessione non cambia automaticamente.

### Dati raccolti

Con `FSR_LEARNING_MODE` impostata a `collect`, `auto` o `manual`, FSR salva in chiaro in `~/.fsr/learning/reviews.sqlite3` i prompt, il contesto aggiunto, le invocazioni, le risposte e i giudizi. Con `off`, o senza la variabile, non crea né il file né la cartella. Claude Code conserva comunque le proprie trascrizioni, che FSR non gestisce.

- **Durata.** `FSR_LEARNING_DAYS` indica per quanti giorni restano i casi (30 se assente, `0` per non farli scadere). I casi scaduti vengono cancellati al primo prompt successivo con la raccolta attiva, e il file viene riscritto. Se disattivi la raccolta, FSR non cancella nulla da solo. I casi raccolti da versioni precedenti restano finché non imposti `FSR_LEARNING_DAYS`.
- **Esportazione.** `uv run fastskillretrieval learning export` stampa identificativi opachi, nomi delle risorse, conteggi e giudizi. Non contiene testo libero.
- **Cancellazione.** `uv run fastskillretrieval learning delete` elimina tutti i casi raccolti e il file `suggestions.jsonl`. Indice, schede e impostazioni restano. Copie di sicurezza e snapshot del disco non vengono toccati.

> [!WARNING]
> `FSR_MODE=suggest` è una scelta separata: per le richieste senza risultati scrive in `~/.fsr/suggestions.jsonl` fino a 12 termini della ricerca. Sono parole prese dal tuo prompt e restano sul disco anche con la raccolta disattivata.

### Modificare una scheda in modo controllato

I giudizi non cambiano da soli la ricerca. Puoi proporre una nuova scheda per un subagent, provarla su casi tenuti da parte e applicarla con un comando. La nuova versione si può sempre annullare. FSR non disattiva e non rimuove risorse, neanche quando vengono usate poco.

```sh
uv run fastskillretrieval learning counts
uv run fastskillretrieval learning propose agent--nome --description "..." --label "..." --description-vs-prompt 3 --name-vs-description 4
uv run fastskillretrieval learning apply 1 --report rapporto.json --final-test casi-finali.json --project "C:\git\MioProgetto"
uv run fastskillretrieval learning rollback 1 --project "C:\git\MioProgetto"
```

`counts` conta per ogni risorsa quante volte è stata proposta, mostrata, invocata, applicata e giudicata utile. `null` significa che il dato non è noto, per esempio perché Claude Code non lo comunica. `propose` salva ragione e differenze in `~/.fsr/proposals/claude.json`, senza testo dei prompt. `apply` e `rollback` ricostruiscono l’indice del progetto indicato (se manca, della cartella corrente).

Il rapporto descrive le prove svolte fuori linea, con due finestre separate:

```json
{
  "development": {"cases_file": "sviluppo.json", "from": "2026-01-01", "to": "2026-01-31"},
  "later": {"cases_file": "successivo.json", "from": "2026-02-01", "to": "2026-02-28"}
}
```

FSR controlla che il periodo successivo inizi dopo la fine dello sviluppo, che i due file di casi siano diversi e che nessuno dei due sia il test finale. **Non controlla che la nuova scheda dia risultati migliori**: quella valutazione resta a te.

<details>
<summary><strong>Provare l’indice distillato e osservare il filtro sperimentale</strong></summary>

Dopo aver generato le schede, esegui questi comandi in PowerShell dalla cartella del clone di FSR. Sostituisci il percorso con quello del progetto da indicizzare.

```powershell
$progetto = "C:\git\MioProgetto"
uv run fastskillretrieval init-index --agent claude --project "$progetto" --distilled --if-stale
Set-Location "$progetto"
$env:FSR_DISTILLED_INDEX = "1"
$env:FSR_CANDIDATE_MODE = "shadow"
claude
```

L’indice sperimentale in `.fsr/experimental-index/` usa le schede per arricchire la ricerca. Le istruzioni provengono dalle definizioni originali. Con la raccolta attiva, `shadow` registra cosa avrebbe fatto il filtro per ogni candidato senza applicarne le decisioni. Per tornare alle impostazioni precedenti, chiudi la finestra e apri un nuovo terminale.

</details>

## Benchmark

**Quanto contesto si risparmia?** Non è dimostrato. Una versione precedente di questa pagina riportava 46.200 e 37.400 token in ingresso in una prova con Claude Code e Haiku: la differenza è 8.800, circa il 19,05%. È un dato storico senza tracce appaiate, quindi origine, cache, perimetro e causa non sono stabiliti. Non va letto come risparmio di FSR.

**Ricerca in questa versione (numeri di sviluppo).** Sui casi di sviluppo, catalogo di 590 risorse: per le richieste con una risorsa la prima posizione è giusta in 26 casi su 37 in italiano e 22 su 23 in inglese; per quelle con due azioni sono complete 20 su 21 e 20 su 20. Il corpus era già noto durante lo sviluppo: sono stime ottimistiche, non una prova finale. Vedi [richieste singole](docs/validation/r03-richieste-singole.md) e [composte](docs/validation/r04-richieste-composte.md).

**Esperimento precedente sul selettore E5 (numeri di sviluppo).** Su 590 risorse, ogni prompt della tabella richiedeva più strumenti. Una richiesta contava come completa solo se il selettore recuperava tutti i gruppi attesi.

| Nuove richieste | Strategia conservativa | Soglia meno restrittiva | Accordo sulla tecnologia |
| --- | ---: | ---: | ---: |
| Italiano | 1/6 | 2/6 | 3/6 |
| Inglese | 1/6 | 4/6 | 4/6 |

Il campione è piccolo e riguarda il selettore sperimentale BM25 + E5. Anche la strategia migliore ha mancato metà delle richieste italiane. La prova misura la selezione delle risorse, mentre il completamento del lavoro da parte di Claude richiede una valutazione separata.

[Metodo e risultati completi](docs/experiments/data/technology-agreement/README.md) · [Configurazione del modello E5](docs/experiments/data/retrieval-it-recheck/README.md)

Per approfondire il problema della ricerca in grandi cataloghi, vedi [ToolRet, Findings of ACL 2025](https://aclanthology.org/2025.findings-acl.1258/) e [ToolRerank, LREC-COLING 2024](https://aclanthology.org/2024.lrec-main.1413/).

## Codex e MCP

**Codex** — Dal clone di FSR esegui `uv run fastskillretrieval install --agent codex`, poi approva l’hook da `/hooks` in Codex. Codex riceve l'hook e due moduli condivisi: ha il nuovo indice e il limite sui termini tradotti, ma non la scelta per tipo, quella per due azioni, il catalogo a cartelle e il learning. Se sullo stesso `FSR_HOME` è installato anche Claude Code, i moduli sono in comune e le scelte per tipo e per due azioni valgono anche per Codex.

**Server MCP** — Per esporre il catalogo via stdio, parti dal [modello di configurazione](examples/mcp-config.template.json). Sostituisci i tre segnaposto con i percorsi assoluti dell’interprete Python, della directory di stato e della cartella delle skill. La [guida italiana](doc/Guida_IT.md) descrive il registro e le operazioni disponibili.

## Aggiornamento e rimozione

Per aggiornare l’integrazione Claude Code, esegui dal clone di FSR i comandi seguenti. Riapri poi Claude Code nel progetto ed esegui `/fsr-init-index`.

```sh
git pull --ff-only
uv sync --frozen
uv run fastskillretrieval install --agent claude
```

Dopo un ritorno a una versione precedente e un nuovo aggiornamento, esegui subito `/fsr-init-index`. Per Codex usa `--agent codex`.

Per rimuovere l’integrazione, esegui `uv run fastskillretrieval uninstall --agent claude`. Gli indici e i dati locali del learning restano sul disco. Per cancellare i dati raccolti esegui prima `uv run fastskillretrieval learning delete`.

---

[Licenza MIT](LICENSE) · [Guida italiana](doc/Guida_IT.md) · [Codice della CLI](src/fastskillretrieval/cli.py)
