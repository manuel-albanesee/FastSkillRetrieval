# Promuovere una versione

I push ordinari su `main` incrementano la patch (`.github/workflows/version.yml`). La minor e la major cambiano solo con una promozione esplicita. Ogni passo irreversibile (push su `main`, merge, tag, pubblicazione, PR in Caronte) richiede l'autorizzazione del proprietario.

## Procedura

1. **Candidata.** Identificala con lo SHA e l'URL del run CI (matrice Linux e Windows). Nessun suffisso RC: lo script tratta solo triplette numeriche. Verdetto secondo [accettazione.md](accettazione.md).
2. **Nessun run in coda.** Attendi che «Bump FSR patch version» abbia finito. Un run di un push precedente, eseguito dopo la promozione, aggiunge una patch sopra di essa.
3. **Promozione.** `python scripts/bump_patch_version.py --set X.Y.Z` (solo in avanti; aggiorna `pyproject.toml`, `uv.lock`, `__version__`), poi `uv lock --check` e un commit. Il push che contiene la promozione non viene incrementato di nuovo.
4. **Commit finale.** Valida lo SHA che contiene la promozione: CI completa e le prove richieste. Se cambia lo SHA, ripeti le prove.
5. **Pacchetto.** Sul commit provato: `uv build --out-dir dist`, `python scripts/verify_package.py dist --install`, poi `sha256sum dist/*`. Registra i digest e pubblica quegli stessi file: una seconda build può avere un digest diverso.
6. **Tag.** `git tag vX.Y.Z <SHA provato>`, mai il nome di un ramo.
7. **Decisione firmata.** SHA, run CI, digest, piattaforme, controlli mancanti, rischi residui e data.

## Tornare alla versione precedente

Prima dell'aggiornamento conserva il wheel o lo SHA precedente (0.4.2: `a7e1d30`) e una copia di `~/.fsr`.

1. Installa la versione precedente sopra la nuova: `git checkout <SHA>`, `uv sync --frozen`, `uv run fastskillretrieval install --agent claude` (o `codex`).
2. Esegui `init-index` (o `/fsr-init-index`). La 0.4.2 legge intanto le copie in `~/.fsr/index/` e `~/.fsr/sources/`.
3. La 0.4.2 raccoglie i dati di learning se `FSR_LEARNING_MODE` non è impostata: impostala a `off` se non li vuoi.
4. Per disinstallare del tutto usa la versione nuova **prima** di tornare indietro. La disinstallazione della 0.4.2 lascia `fsr-clauses.cjs` e `fsr-directory.cjs` in `~/.fsr/hooks/`, e quella di Codex rimuove anche il mod di Claude.
5. Se poi aggiorni di nuovo, esegui subito `init-index`: fino ad allora il nuovo hook legge l'ultima generazione pubblicata prima del ritorno.

Schema del registro invariato tra 0.4.2 e questa versione. Se cambia, prova il ritorno sui dati prima di rilasciare.

## Caronte

Solo dopo l'accettazione: PR separata in Caronte per il pin in `fsr-setup.cjs`. Verifica in un progetto pulito installazione, MCP, query ECC, aggiornamento e ritorno. Se fallisce, resta il pin precedente.
