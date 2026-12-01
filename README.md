# FastSkillRetrieval

**Claude Code trova skill, subagent e comandi pertinenti alla richiesta che hai appena scritto.**

Quando installi una raccolta di skill e agenti, il catalogo cresce. Claude deve capire quali strumenti servono davvero, anche quando tu scrivi in italiano e le descrizioni sono in inglese. FastSkillRetrieval (FSR) cerca nel tuo catalogo prima che Claude elabori il messaggio e gli passa una selezione mirata.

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

La raccolta locale è attiva di default anche quando la ricerca non restituisce candidati. FSR salva il prompt, i candidati, il contesto passato a Claude, le invocazioni osservate e la risposta finale disponibile. La revisione parte quando lanci uno dei due comandi e usa le informazioni del singolo caso. I giudizi del modello e quelli confermati da te vengono registrati con la rispettiva origine. Puoi usarli per verificare se una modifica al retrieval recupera più strumenti utili o produce più suggerimenti fuori tema.

Il database `~/.fsr/learning/reviews.sqlite3` contiene testo in chiaro. Quando lanci una revisione, Claude riceve i dati del caso. Per disattivare la raccolta e la revisione, imposta `FSR_LEARNING_MODE=off` prima di avviare Claude Code. In PowerShell usa `$env:FSR_LEARNING_MODE = "off"`.

## Come è fatto il retrieval

```mermaid
flowchart TD
    Catalogo["Skill, subagent e comandi installati"] --> Indice["Indice locale FTS5"]
    Prompt["Prompt dell’utente"] --> Query["Termini del prompt ed equivalenti IT–EN"]
    Indice --> Ricerca["Ricerca BM25 e soglie di pertinenza"]
    Query --> Ricerca
    Ricerca --> Soglia{"Ci sono candidati pertinenti?"}
    Soglia -->|Sì| Selezione["Nomi, descrizioni e istruzioni selezionate"]
    Soglia -->|No| Astensione["Nessun suggerimento FSR"]
    Selezione --> Claude["Claude Code elabora la richiesta"]
    Astensione --> Claude
```

1. **Indicizzazione.** FSR raccoglie skill, subagent e comandi disponibili dalle installazioni utente, dal progetto e dai plugin abilitati. Crea un indice locale **SQLite FTS5**. Per i subagent pulisce le descrizioni e può arricchire gli alias con termini bilingui.
2. **Preparazione della query.** All’invio del prompt il collegamento a Claude Code estrae i termini utili e aggiunge equivalenti dal glossario italiano-inglese. La ricerca usa termini letterali e distingue sigle come `C`, `C++` e `C#`.
3. **Ranking.** FTS5 ordina i candidati con **BM25 pesato**. Il peso è 5 per le descrizioni, 4 per le funzionalità e i contesti d’uso, 3 per gli alias e 2 per le tecnologie. Il filtro considera sia la qualità assoluta del risultato sia la distanza dal migliore. Una seconda ricerca riservata ai subagent può aggiungere candidati qualificati rimasti fuori dalla graduatoria generale.
4. **Selezione del contesto.** FSR misura la copertura dei termini del prompt, dando meno peso alle corrispondenze ottenute tramite traduzione. Per una corrispondenza forte può includere le istruzioni della skill. Per i subagent passa i riferimenti utili a Claude. Le istruzioni e le descrizioni già caricate vengono deduplicate nella sessione e il testo iniettato ha un limite.
5. **Valutazione.** I benchmark riproducono prompt con risultati attesi e misurano il recupero, la posizione del risultato corretto e i suggerimenti fuori tema. Includono anche richieste per cui FSR dovrebbe astenersi. Il glossario aiuta con l’italiano, mentre negazioni, ambiguità e informazioni implicite possono ancora causare errori.

## Altre modalità d’uso

FSR può funzionare anche come server MCP, oppure essere usato da altri client per consultare l’indice. L’integrazione con Codex si installa con `uv run fastskillretrieval install --agent codex` e richiede di autorizzare il collegamento da `/hooks`. I comandi di learning descritti sopra sono per Claude Code. [Guida completa in italiano](doc/Guida_IT.md) · [Configurazione MCP di esempio](examples/mcp-config.template.json)

Per rimuovere l’integrazione con Claude Code, esegui `uv run fastskillretrieval uninstall --agent claude` dalla cartella di FSR. I dati locali sono conservati separatamente.

## Licenza

[MIT](LICENSE)
