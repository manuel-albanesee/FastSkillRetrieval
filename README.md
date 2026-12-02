# FastSkillRetrieval

## Retrieval di skill, subagent e comandi in tutto il catalogo

**FastSkillRetrieval (FSR) parte dalla tua richiesta e cerca nell’intero catalogo locale indicizzato, soprattutto tra skill e subagent, oltre che tra i comandi slash.** Include le risorse rilevate nell’installazione utente, nel progetto e nei plugin abilitati. Prima che Claude Code elabori il messaggio, FSR gli segnala le risorse più pertinenti. Puoi descrivere il lavoro da fare senza ricordare il nome esatto della skill o del subagent.

**Perché serve anche in Claude Code.** Claude usa le descrizioni delle skill e dei subagent per capire quando chiamarli. Quando il catalogo delle skill supera il budget del contesto, Claude Code conserva i nomi ma omette alcune descrizioni. Anche le descrizioni dei subagent occupano spazio nel contesto. L’indice di FSR permette di cercare una risorsa anche quando la sua descrizione è assente dal contesto della sessione. [Documentazione Claude Code sulle skill](https://code.claude.com/docs/en/skills) · [Documentazione sui subagent](https://code.claude.com/docs/en/sub-agents)

**Cosa aggiunge rispetto a `Grep`.** `Grep` trova nei file le righe che corrispondono a un pattern. FSR parte dal prompt, cerca nelle descrizioni, nelle funzioni, negli alias e nelle tecnologie del catalogo, poi ordina i candidati per pertinenza. Il glossario italiano–inglese aiuta a trovare risorse descritte in inglese a partire da richieste in italiano. [Riferimento ufficiale per `Grep`](https://code.claude.com/docs/en/tools-reference#grep-tool-behavior)

### Cosa mostrano le ricerche

- **ToolRet (Findings of ACL 2025)** valuta il recupero su circa 43.000 strumenti e 7.600 richieste. Gli autori osservano che una selezione poco pertinente riduce la percentuale di compiti completati. [Pubblicazione](https://aclanthology.org/2025.findings-acl.1258/)
- **ToolRerank (LREC-COLING 2024)** mostra che riordinare i candidati migliora la qualità del recupero e, negli esperimenti dello studio, i risultati dell’esecuzione. [Pubblicazione](https://aclanthology.org/2024.lrec-main.1413/)

Questi studi misurano il recupero di strumenti per modelli linguistici. Le misure specifiche di FSR sono riportate più sotto.

| Quando usi Claude Code | Cosa cambia con FSR |
|---|---|
| Scrivi «semplifica questo componente Angular» senza ricordare il nome della skill | FSR cerca anche gli equivalenti inglesi e segnala le risorse corrispondenti già installate. |
| Una skill è chiaramente pertinente | FSR può passare direttamente le istruzioni della skill a Claude. |
| Un subagent sembra adatto | Claude riceve il nome e, quando disponibile, una breve descrizione per decidere se chiamarlo. |
| La ricerca non trova corrispondenze sufficienti | Claude riceve il prompt senza suggerimenti di FSR. |

### Cosa abbiamo misurato

In una prova con Claude Code e Haiku, FSR ha ridotto i token in ingresso della sessione di **8.800**, circa il **19%**, alleggerendo la lista degli agenti e recuperando le descrizioni su richiesta.

```mermaid
xychart-beta
    title "Token in ingresso nella sessione di prova"
    x-axis ["Senza FSR", "Con FSR"]
    y-axis "Token" 0 --> 50000
    bar [46200, 37400]
```

Senza FSR erano **46.200 token**, con FSR **37.400**. Il risparmio dipende dal catalogo e dai prompt. La sola ricerca nell’indice ha richiesto circa **1–4 ms** nelle misure del progetto.

## Installa in Claude Code

Servono **Python 3.13**, **Node.js 22.5 o successivo**, **Git**, **uv** e **Claude Code**. Esegui questi comandi in PowerShell o nel terminale dalla cartella in cui vuoi clonare FSR.

```sh
git clone --branch exp/retrieval-it https://github.com/manuel-albanesee/FastSkillRetrieval.git
cd FastSkillRetrieval
uv sync --frozen
uv run fastskillretrieval install --agent claude
```

L’installazione registra il collegamento a Claude Code, aggiunge i comandi e prova a costruire l’indice. Su un catalogo ampio la prima costruzione può richiedere qualche minuto. Apri una nuova sessione di Claude Code dalla cartella del progetto su cui vuoi lavorare ed esegui `/fsr-init-index` per includere anche le risorse specifiche del progetto. Da lì puoi scrivere richieste normali.

## Aggiorna FSR

Dalla cartella **FastSkillRetrieval** clonata sopra:

```sh
git pull --ff-only
uv sync --frozen
uv run fastskillretrieval install --agent claude
```

Riapri Claude Code ed esegui `/fsr-init-index` dalla cartella del progetto. Usa lo stesso comando dopo aver aggiunto o aggiornato plugin, skill o subagent. Se il catalogo è già aggiornato, FSR riusa l’indice.

## Comandi da usare in Claude Code

| Comando | Quando usarlo |
|---|---|
| `/fsr-init-index` | Alla prima apertura in un progetto o dopo aver cambiato le risorse installate. Include anche un passaggio facoltativo per rivedere le descrizioni dei subagent. |
| `/fsr-learn-auto` | Per far giudicare a Claude i casi in attesa raccolti nella chat corrente. |
| `/fsr-learn-manual` | Per esaminare i casi della chat uno alla volta, decidere quali risorse erano pertinenti e confermare il giudizio. |

### Come funziona il learning

La raccolta locale è attiva di default anche quando FSR si astiene. Ogni caso salva i
candidati trovati, quelli passati al renderer, il contesto effettivamente iniettato e
la decisione del filtro con motivo, versione, punteggio e soglia quando disponibili.
Una ricerca senza candidati e una lista bloccata dal filtro sono distinguibili anche
quando Claude riceve solo il prompt. FSR registra inoltre le invocazioni osservate
e la risposta finale disponibile.

Il banner di avvio suggerisce `/fsr-learn-auto` per distillare tutto il catalogo
attivo e poi rivedere i casi d’uso raccolti nella sessione. Per i casi incerti
suggerisce `/fsr-learn-manual`. Il comando manuale riprende dalla chat
corrente anche i casi già giudicati dal modello quando è rimasto un dubbio sulla
decisione, sull’intento o su un candidato. FSR conserva il giudizio automatico
iniziale anche dopo la tua conferma. Il campo `tool_intent` indica se
la richiesta beneficia di uno strumento specializzato, anche quando il catalogo non
ne contiene uno adatto. Può valere `needed`, `unneeded` o `uncertain`. Il punteggio
del classificatore è un dato diagnostico separato dai giudizi. I casi precedenti
restano leggibili e i nuovi giudizi sono raccolti per valutazioni e ricalibrazioni
offline.

Il database `~/.fsr/learning/reviews.sqlite3` contiene testo in chiaro. Quando lanci una revisione, Claude riceve i dati del caso. Per disattivare la raccolta e la revisione, imposta `FSR_LEARNING_MODE=off` prima di avviare Claude Code. In PowerShell usa `$env:FSR_LEARNING_MODE = "off"`.

### Distillazione del catalogo prima della revisione

Entrambi i comandi di learning usano lo stesso percorso in due fasi. Il subagent
incaricato distilla le definizioni attive nel catalogo Claude in piccoli batch.
L’hook verifica gli ID, le impronte delle fonti e i campi obbligatori, salva le schede
e apre la revisione dei casi quando il catalogo pianificato è completo. Le schede
indicano quando usare la risorsa, eventuali limiti e prerequisiti ed esempi IT/EN.
Per le definizioni lunghe il subagent riceve un estratto dichiarato come tale.

Le schede Markdown vengono scritte in `<root-progetto>/.fsr/distilled/`, nelle cartelle
`skills/`, `agents/` e `commands/`. La cartella `runs/` contiene lo stato delle due fasi
e le impronte delle schede verificate. In un worktree Git FSR risale alla sua root.
Fuori da Git usa la cartella da cui parte il learning.

Il primo avvio elabora le risorse attive del catalogo. I successivi riusano le schede
valide e rigenerano quelle mancanti o con fonte modificata. Ripetendo il comando
dopo un’interruzione, FSR riprende i batch dello stesso catalogo. Nel learning
automatico il subagent prosegue con i giudizi. Nel manuale propone i casi con le
relative schede e lascia a te la conferma. La revisione usa le schede come evidenza
a fianco delle fonti originali. Per leggere le risorse appena installate, aggiorna
il catalogo con `/fsr-init-index` prima del learning.

### Provare l’indice distillato e osservare il filtro per candidato

Aggiorna l’hook con il comando di installazione, poi costruisci l’indice sperimentale
dalla root del progetto, una volta generate le schede.

```sh
fastskillretrieval init-index --agent claude --project . --distilled --if-stale
```

Le schede valide di skill e agent aggiungono criteri d’uso e parole chiave alle
descrizioni già indicizzate. Le definizioni originali continuano a fornire le
istruzioni. L’indice vive nel progetto, in `.fsr/experimental-index/`, e viene
selezionato quando avvii Claude Code con `FSR_DISTILLED_INDEX=1`. Per includere
il percorso delle richieste composte, costruisci la generazione con
`--compound-model <cartella-modello-E5>` e imposta `FSR_COMPOUND_PYTHON` sul
Python che ha le dipendenze del selettore.

Aggiungi `FSR_CANDIDATE_MODE=shadow` per registrare nei casi di learning la
decisione proposta per ogni candidato (**scarta**, **mostra il nome**,
**carica le istruzioni**) e la consegna che ne risulterebbe entro i limiti
dell’hook. Il contesto ricevuto da Claude segue la politica corrente.

```powershell
$env:FSR_DISTILLED_INDEX = "1"
$env:FSR_CANDIDATE_MODE = "shadow"
claude
```

## Come è fatto il retrieval

```mermaid
flowchart TD
    Catalogo["Skill, subagent e comandi installati"] --> Indice["Indice locale FTS5"]
    Prompt["Prompt dell’utente"] --> Query["Termini del prompt ed equivalenti IT–EN"]
    Indice --> Ricerca["Ricerca BM25 e soglie di pertinenza"]
    Query --> Ricerca
    Ricerca --> Soglia{"Ci sono candidati pertinenti?"}
    Soglia -->|Sì| Intento{"Il filtro d’intento lascia passare il prompt?"}
    Intento -->|Sì| Selezione["Nomi, descrizioni e istruzioni selezionate"]
    Intento -->|No| Astensione
    Soglia -->|No| Astensione["Nessun suggerimento FSR"]
    Selezione --> Claude["Claude Code elabora la richiesta"]
    Astensione --> Claude
```

1. **Indicizzazione.** FSR raccoglie skill, subagent e comandi disponibili dalle installazioni utente, dal progetto e dai plugin abilitati. Crea un indice locale **SQLite FTS5**. Per i subagent pulisce le descrizioni e può arricchire gli alias con termini bilingui.
2. **Preparazione della query.** All’invio del prompt il collegamento a Claude Code estrae i termini utili e aggiunge equivalenti dal glossario italiano-inglese. La ricerca usa termini letterali e distingue sigle come `C`, `C++` e `C#`.
3. **Ranking.** FTS5 ordina i candidati con **BM25 pesato**. Il peso è 5 per le descrizioni, 4 per le funzionalità e i contesti d’uso, 3 per gli alias e 2 per le tecnologie. Il filtro considera sia la qualità assoluta del risultato sia la distanza dal migliore. Una seconda ricerca riservata ai subagent può aggiungere candidati qualificati rimasti fuori dalla graduatoria generale.
4. **Filtro d’intento in Claude Code.** Dopo il ranking, alcune regole riconoscono le richieste puramente testuali. Negli altri casi, un classificatore locale bilingue basato su TF-IDF e regressione logistica decide se passare la lista al renderer. Il modello gira nello stesso processo Node dell’hook. Usa `FSR_INTENT_MODE=shadow` per osservare la decisione nei casi di learning senza applicarla oppure `FSR_INTENT_MODE=off` per disattivare il filtro. Reinstalla FSR per aggiornare l’hook e il modello.
5. **Selezione del contesto.** FSR misura la copertura dei termini del prompt, dando meno peso alle corrispondenze ottenute tramite traduzione. Per una corrispondenza forte può includere le istruzioni della skill. Per i subagent passa i riferimenti utili a Claude. Le istruzioni e le descrizioni già caricate vengono deduplicate nella sessione e il testo iniettato ha un limite.
6. **Valutazione.** I benchmark riproducono prompt con risultati attesi e misurano il recupero, la posizione del risultato corretto e i suggerimenti fuori tema. Includono anche richieste per cui FSR dovrebbe astenersi. Il glossario aiuta con l’italiano, mentre negazioni, ambiguità e informazioni implicite possono ancora causare errori.

Nella variante sperimentale sviluppata a parte, il selettore opzionale per richieste composte combina BM25, un encoder multilingue E5 locale e segnali sul tipo di azione. Serve per richieste esplicite come «chiedi a un subagent di fare la review e trova il comando per eseguire i test». Se il selettore è disponibile ma non trova una coppia valida, si torna alla ricerca ordinaria. [Ricetta del modello](docs/experiments/data/retrieval-it-recheck/README.md) · [Confronto delle strategie](docs/experiments/data/technology-agreement/README.md)

## Altre modalità d’uso

FSR può funzionare anche come server MCP, oppure essere usato da altri client per consultare l’indice. L’integrazione con Codex si installa con `uv run fastskillretrieval install --agent codex` e richiede di autorizzare il collegamento da `/hooks`. I comandi di learning descritti sopra sono per Claude Code. [Guida completa in italiano](doc/Guida_IT.md) · [Configurazione MCP di esempio](examples/mcp-config.template.json)

Per rimuovere l’integrazione con Claude Code, esegui `uv run fastskillretrieval uninstall --agent claude` dalla cartella di FSR. I dati locali sono conservati separatamente.

## Licenza

[MIT](LICENSE)
