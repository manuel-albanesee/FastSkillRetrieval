<div align="center">

  <!-- Banner grafico minimale generato via SVG/Placehold o sostituibile con un logo custom -->
  <img src="https://placehold.co/900x200/0f172a/38bdf8?text=FastSkillRetrieval+(FSR)&font=montserrat" alt="FastSkillRetrieval Banner" width="100%" />

  <br /><br />

  <!-- Badge di stato e stack -->
  <p>
    <a href="LICENSE">
      <img src="https://img.shields.io/badge/License-MIT-blue.svg?style=for-the-badge" alt="License: MIT" />
    </a>
    <img src="https://img.shields.io/badge/Python-3.13+-3776AB.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.13+" />
    <img src="https://img.shields.io/badge/Node.js-22.5+-339933.svg?style=for-the-badge&logo=nodedotjs&logoColor=white" alt="Node.js 22.5+" />
    <img src="https://img.shields.io/badge/Package_Manager-uv-DE5FE9.svg?style=for-the-badge" alt="uv" />
    <img src="https://img.shields.io/badge/Search-SQLite_FTS5_%7C_BM25-003B57.svg?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite FTS5" />
    <img src="https://img.shields.io/badge/Claude_Code-Hook_%26_MCP-D97757.svg?style=for-the-badge" alt="Claude Code Hook & MCP" />
  </p>

  <p align="center">
    <strong>Trova istantaneamente skill, subagent e comandi pertinenti in Claude Code — anche quando scrivi in italiano e le descrizioni sono in inglese.</strong>
  </p>

  <p align="center">
    <a href="#-installazione-rapida-claude-code">Installazione</a> •
    <a href="#-cosa-cambia-nella-pratica">Come funziona</a> •
    <a href="#-routing-intelligente-dei-subagent">Subagent</a> •
    <a href="#-benchmark-e-impatto-sui-token">Benchmark</a> •
    <a href="#-comandi-disponibili-in-claude-code">Comandi</a> •
    <a href="#-architettura-del-retrieval">Architettura</a>
  </p>

</div>

---

## Retrieval di skill, subagent e comandi in tutto il catalogo

**FastSkillRetrieval (FSR) parte dalla tua richiesta e cerca nell’intero catalogo locale indicizzato, soprattutto tra skill e subagent, oltre che tra i comandi slash.** Include le risorse rilevate nell’installazione utente, nel progetto e nei plugin abilitati. Prima che Claude Code elabori il messaggio, FSR gli segnala le risorse più pertinenti. Puoi descrivere il lavoro da fare senza ricordare il nome esatto della skill o del subagent.

**Perché serve anche in Claude Code.** Claude usa le descrizioni delle skill e dei subagent per capire quando chiamarli. Quando il catalogo delle skill supera il budget del contesto, Claude Code conserva i nomi ma omette alcune descrizioni. Anche le descrizioni dei subagent occupano spazio nel contesto. L’indice di FSR permette di cercare una risorsa anche quando la sua descrizione è assente dal contesto della sessione. [Documentazione Claude Code sulle skill](https://code.claude.com/docs/en/skills) · [Documentazione sui subagent](https://code.claude.com/docs/en/sub-agents)

**Cosa aggiunge rispetto a `Grep`.** `Grep` trova nei file le righe che corrispondono a un pattern. FSR parte dal prompt, cerca nelle descrizioni, nelle funzioni, negli alias e nelle tecnologie del catalogo, poi ordina i candidati per pertinenza. Il glossario italiano–inglese aiuta a trovare risorse descritte in inglese a partire da richieste in italiano. [Riferimento ufficiale per `Grep`](https://code.claude.com/docs/en/tools-reference#grep-tool-behavior)

### Cosa mostrano le ricerche

- **ToolRet (Findings of ACL 2025)** valuta il recupero su circa 43.000 strumenti e 7.600 richieste. Gli autori osservano che una selezione poco pertinente riduce la percentuale di compiti completati. [Pubblicazione](https://aclanthology.org/2025.findings-acl.1258/)
- **ToolRerank (LREC-COLING 2024)** mostra che riordinare i candidati migliora la qualità del recupero e, negli esperimenti dello studio, i risultati dell’esecuzione. [Pubblicazione](https://aclanthology.org/2024.lrec-main.1413/)

Questi studi misurano il recupero di strumenti per modelli linguistici. Le misure specifiche di FSR sono riportate più sotto.

---

## ⚡ Cosa cambia nella pratica

Il diagramma seguente mostra come FSR filtra e arricchisce il prompt in tempo reale prima che venga elaborato da Claude Code:

```mermaid
flowchart LR
    A["💬 Prompt Utente (IT)<br/><i>'semplifica questo componente Angular'</i>"] --> B{"⚡ FSR Hook"}
    B --> C["🌐 Espansione Glossario<br/>IT ➔ EN + Sigle Tecniche"]
    C --> D["🗄️ Indice Locale<br/>SQLite FTS5 + BM25"]
    D --> E{"Pertinenza e intento?"}
    E -- "Skill trovata" --> F["📄 Inietta istruzioni<br/>della skill"]
    E -- "Subagent adatto" --> G["🤖 Suggerisce nome<br/>e descrizione breve"]
    E -- "Astensione" --> H["Nessun suggerimento FSR"]
    F & G & H --> I["🧠 Claude Code"]

    style B fill:#4338ca,stroke:#312e81,color:#fff
    style D fill:#0ea5e9,stroke:#0369a1,color:#fff
    style I fill:#10b981,stroke:#047857,color:#fff
```

| Scenario in Claude Code | Comportamento con FSR |
| :--- | :--- |
| **Scrivi in italiano** senza ricordare il nome della skill *(es. «semplifica questo componente Angular»)* | Cerca anche gli equivalenti inglesi e segnala le risorse corrispondenti già installate. |
| **Una skill è chiaramente pertinente** | Passa direttamente le istruzioni della skill a Claude, evitando passaggi intermedi. |
| **Un subagent sembra adatto** | Fornisce nome e breve descrizione per permettere a Claude di decidere se delegare. |
| **La ricerca non trova corrispondenze** | Non aggiunge suggerimenti fuori tema, lasciando il contesto intatto. |

---

## 🤖 Routing intelligente dei subagent e risparmio contesto

I subagent hanno spesso descrizioni lunghe e verbosamente formattate che occupano migliaia di token se caricate tutte in blocco nella lista agenti. FSR alleggerisce la lista iniziale e recupera le descrizioni pulite **solo su richiesta**, combinando indicizzazione bilingue e ricerca a doppia passata:

```mermaid
flowchart LR
    subgraph PRIMA["❌ PRIMA (Senza FSR) — 46.200 token"]
        direction TB
        P1["📚 Intero catalogo Subagent<br/>caricato in blocco nel contesto"] --> P2["🐘 Descrizioni lunghe e verbosamente<br/>formattate per ogni agente"]
        P2 --> P3["💸 Alto consumo di token<br/>ad ogni turno della sessione"]
    end

    subgraph DOPO["✅ DOPO (Con FSR) — 37.400 token (-8.800 / -19%)"]
        direction TB
        D1["🧹 Indicizzazione SQLite FTS5<br/>Descrizioni pulite + Alias IT/EN"] --> D2["🎯 Ricerca a Doppia Passata<br/>Seleziona solo i subagent pertinenti"]
        D2 --> D3["🪶 Injection On-Demand<br/>Passa solo Nome + Breve descrizione"]
    end

    PRIMA -. "Alleggerimento lista agenti<br/>& retrieval su richiesta" .-> DOPO

    style PRIMA fill:#fef2f2,stroke:#ef4444,color:#7f1d1d
    style DOPO fill:#ecfdf5,stroke:#10b981,color:#065f46
    style D2 fill:#6366f1,stroke:#4338ca,color:#fff
```

<details>
<summary><strong>🔍 Espandi il flusso interno di ricerca a doppia passata per i subagent</strong></summary>

```mermaid
flowchart TB
    subgraph FASE1["1. Indicizzazione & Pulizia"]
        RAW["📦 Subagent installati<br/>(Utente, Progetto, Plugin)"] --> CLEAN["🧹 Pulizia descrizioni<br/>+ Revisione opzionale (/fsr-init-index)"]
        CLEAN --> ALIAS["🏷️ Arricchimento Alias bilingui<br/>(IT / EN)"]
        ALIAS --> IDX[("🗄️ Indice SQLite FTS5")]
    end

    subgraph FASE2["2. Ricerca a Doppia Passata (Runtime)"]
        Q["💬 Prompt Utente"] --> PASS1["🔍 1ª Passata: Graduatoria generale<br/>(Skill + Comandi + Subagent)"]
        IDX --> PASS1
        PASS1 --> CHECK{"Subagent rimasto<br/>fuori dal top?"}
        CHECK -- "Sì" --> PASS2["🎯 2ª Passata riservata ai Subagent<br/>Recupera candidati qualificati"]
        IDX --> PASS2
        CHECK -- "No" --> FILTER["⚖️ Filtro qualità & deduplicazione"]
        PASS2 --> FILTER
    end

    subgraph FASE3["3. Delega Leggera a Claude"]
        FILTER --> INJECT["📋 Inietta solo Nome + Breve descrizione<br/><i>(nessun prompt completo pre-caricato)</i>"]
        INJECT --> CLAUDE["🧠 Claude Code decide<br/>se invocare il subagent"]
    end

    style IDX fill:#0ea5e9,stroke:#0369a1,color:#fff
    style PASS2 fill:#6366f1,stroke:#4338ca,color:#fff
    style CLAUDE fill:#10b981,stroke:#047857,color:#fff
```
</details>

---

## 📊 Benchmark e impatto sui token

In un test su una sessione reale con **Claude Code + Haiku**, FSR ha ridotto i token in ingresso alleggerendo la lista degli agenti e recuperando le descrizioni su richiesta:

```text
Token in ingresso (Sessione Claude Code + Haiku)

Senza FSR  ██████████████████████████████████████████████  46.200 token
Con FSR    █████████████████████████████████████           37.400 token  (-19% / -8.800 token)
```

| Metrica | Senza FSR | Con FSR | Miglioramento |
| :--- | :---: | :---: | :---: |
| **Token in ingresso (sessione)** | `46.200` | **`37.400`** | **`-8.800 token (~19%)`** |
| **Latenza di ricerca nell'indice** | — | **`1–4 ms`** | Ricerca locale |

> 💡 *Nota: il risparmio effettivo dipende dalla dimensione del catalogo agenti/skill installato e dai prompt inviati.*

---

## 🚀 Installazione rapida (Claude Code)

### Prerequisiti
* **Python** `3.13+` e **[uv](https://docs.astral.sh/uv/)**
* **Node.js** `22.5+`
* **Git** e **Claude Code**

### Setup
Esegui questi comandi dal terminale (o PowerShell) nella cartella in cui vuoi clonare il repository:

```bash
git clone https://github.com/manuel-albanesee/FastSkillRetrieval.git
cd FastSkillRetrieval
uv sync --frozen
uv run fastskillretrieval install --agent claude
```

L'installer registra l'hook su Claude Code, aggiunge i comandi slash e avvia la prima indicizzazione (su cataloghi molto ampi può richiedere qualche minuto).

### Primo avvio nel tuo progetto
1. Apri una nuova sessione di **Claude Code** nella cartella del progetto su cui vuoi lavorare.
2. Esegui `/fsr-init-index` per indicizzare anche le risorse locali del progetto.
3. Inizia a lavorare normalmente.

---

## 🛠️ Comandi disponibili in Claude Code

| Comando | Quando usarlo |
| :--- | :--- |
| `/fsr-init-index` | Alla prima apertura in un progetto o dopo aver installato/aggiornato plugin, skill o subagent. Include un passaggio opzionale per rivedere le descrizioni dei subagent. |
| `/fsr-learn-auto` | Fa valutare automaticamente a Claude i casi raccolti nella sessione corrente per misurare l'accuratezza del retrieval. |
| `/fsr-learn-manual` | Permette di ispezionare uno a uno i casi della chat e confermare manualmente quali risorse erano pertinenti. |

---

## 🔄 Aggiornamento e Disinstallazione

<details>
<summary><strong>Aggiornare FSR</strong></summary>

Dalla cartella locale di `FastSkillRetrieval`:
```bash
git pull --ff-only
uv sync --frozen
uv run fastskillretrieval install --agent claude
```
Riapri Claude Code ed esegui `/fsr-init-index` nella cartella del progetto (se il catalogo non è cambiato, l'indice esistente viene riutilizzato).
</details>

<details>
<summary><strong>Rimuovere l'integrazione</strong></summary>

Dalla cartella locale di `FastSkillRetrieval`:
```bash
uv run fastskillretrieval uninstall --agent claude
```
*I dati locali e i database vengono conservati separatamente e non vengono eliminati automaticamente.*
</details>

---

## 🧠 Architettura del retrieval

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

Il selettore opzionale per richieste composte combina BM25, un encoder multilingue E5 locale e segnali sul tipo di azione. Serve per richieste esplicite come «chiedi a un subagent di fare la review e trova il comando per eseguire i test». Se il selettore è disponibile ma non trova una coppia valida, si torna alla ricerca ordinaria. [Ricetta del modello](docs/experiments/data/retrieval-it-recheck/README.md) · [Confronto delle strategie](docs/experiments/data/technology-agreement/README.md)

---

## 🔒 Privacy e Modalità Learning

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

---

La ricerca lessicale usa la tassonomia per riconoscere tecnologia e attività. Quando riconosce
una sola tecnologia ma nessuna attività, FSR propone le risorse pertinenti per nome.
Consulta il [workflow di retrieval](doc/Workflow_retrieval_coding.md) per i dettagli e le opzioni.

## 🔌 Altri client e MCP

Oltre a Claude Code, FSR può operare come **server MCP** o integrarsi con altri client:
* **Codex:** `uv run fastskillretrieval install --agent codex` (richiede l'autorizzazione dell'hook tramite `/hooks`).
* **Documentazione:** [Guida completa in italiano](doc/Guida_IT.md) · [Configurazione MCP di esempio](examples/mcp-config.template.json)

---

## 📄 Licenza

Distribuito sotto licenza [MIT](LICENSE).
