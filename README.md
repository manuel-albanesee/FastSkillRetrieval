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

Quando installi decine di skill, plugin e subagent, il catalogo cresce e il contesto di Claude si appesantisce. Inoltre, se scrivi prompt in **italiano** mentre le descrizioni degli strumenti sono in **inglese**, il modello fatica a individuare lo strumento giusto.

**FastSkillRetrieval (FSR)** intercetta il prompt prima che raggiunga Claude, interroga in **1–4 ms** un indice locale SQLite FTS5 con espansione bilingue e inietta solo le risorse davvero pertinenti.

---

## ⚡ Cosa cambia nella pratica

Il diagramma seguente mostra come FSR filtra e arricchisce il prompt in tempo reale prima che venga elaborato da Claude Code:

```mermaid
flowchart LR
    A["💬 Prompt Utente (IT)<br/><i>'semplifica questo componente Angular'</i>"] --> B{"⚡ FSR Hook<br/>(1–4 ms)"}
    B --> C["🌐 Espansione Glossario<br/>IT ➔ EN + Sigle Tecniche"]
    C --> D["🗄️ Indice Locale<br/>SQLite FTS5 + BM25"]
    D --> E{"Pertinenza?"}
    E -- "Skill trovata" --> F["📄 Inietta istruzioni<br/>della skill"]
    E -- "Subagent adatto" --> G["🤖 Suggerisce nome<br/>e descrizione breve"]
    E -- "Nessun match" --> H["✨ Prompt pulito<br/>(zero rumore)"]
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
| **Latenza di ricerca nell'indice** | — | **`1–4 ms`** | **Tempo reale** |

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
git clone --branch exp/retrieval-it https://github.com/manuel-albanesee/FastSkillRetrieval.git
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

<details>
<summary><strong>Espandi per i dettagli tecnici su indicizzazione, BM25 e valutazione</strong></summary>

```mermaid
graph TD
    subgraph Indicizzazione
        S1[Skill & Comandi] --> DB[(SQLite FTS5)]
        S2[Subagent & Plugin] --> CLEAN[Pulizia descrizioni + Alias IT/EN] --> DB
    end

    subgraph Query & Ranking BM25
        Q[Prompt Utente] --> TOK[Estrazione termini + Glossario IT-EN]
        TOK --> BM25["Scoring BM25 Pesato<br/>• Descrizioni: 5x<br/>• Funzionalità/Uso: 4x<br/>• Alias: 3x<br/>• Tecnologie: 2x"]
        DB --> BM25
        BM25 --> FILT[Filtro soglia assoluta + distanza dal top]
        FILT --> DEDUP[Deduplicazione sessione & Budget token]
    end
```

1. **Indicizzazione (`SQLite FTS5`):** Raccoglie skill, subagent e comandi da installazioni utente, progetto e plugin abilitati. Pulisce le descrizioni dei subagent e arricchisce gli alias con termini bilingui.
2. **Preparazione della query:** All'invio del prompt, l'hook estrae i termini chiave e aggiunge equivalenti dal glossario italiano-inglese, preservando sigle tecniche come `C`, `C++` e `C#`.
3. **Ranking (`BM25` pesato):**
   * **Peso `5`:** Descrizioni
   * **Peso `4`:** Funzionalità e contesti d'uso
   * **Peso `3`:** Alias
   * **Peso `2`:** Tecnologie
   * Filtra i risultati combinando soglia di qualità assoluta e distanza dal miglior candidato, eseguendo una seconda passata dedicata ai subagent.
4. **Selezione e deduplicazione del contesto:** Misura la copertura dei termini del prompt (pesando meno i match da traduzione), deduplica istruzioni già caricate nella sessione e rispetta un budget massimo di caratteri iniettati.
5. **Valutazione e limiti:** I benchmark verificano recall, posizione del risultato corretto e astensione su prompt non pertinenti. Negazioni complesse, forte ambiguità e richieste implicite restano aree di miglioramento attivo.
</details>

---

## 🔒 Privacy e Modalità Learning

Per permetterti di misurare se una modifica al retrieval migliora il recupero o introduce falsi positivi, FSR registra localmente (in `~/.fsr/learning/reviews.sqlite3`) il prompt, i candidati estratti, gli strumenti invocati e la risposta finale.

> ⚠️ **Nota sulla privacy:** Il database locale contiene testo in chiaro. Quando lanci `/fsr-learn-auto` o `/fsr-learn-manual`, i dati del caso vengono inviati a Claude per la revisione.

Per disabilitare completamente la raccolta locale, imposta la variabile d'ambiente prima di avviare Claude Code:

```bash
# Linux / macOS
export FSR_LEARNING_MODE=off

# Windows (PowerShell)
$env:FSR_LEARNING_MODE = "off"
```

---

## 🔌 Altri client e MCP

Oltre a Claude Code, FSR può operare come **server MCP** o integrarsi con altri client:
* **Codex:** `uv run fastskillretrieval install --agent codex` (richiede l'autorizzazione dell'hook tramite `/hooks`).
* **Documentazione:** [Guida completa in italiano](#) · [Configurazione MCP di esempio](#) *(aggiorna questi link con i percorsi relativi del tuo repo, es. `docs/guida-it.md`)*

---

## 📄 Licenza

Distribuito sotto licenza [MIT](LICENSE).
