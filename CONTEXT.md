# Sviluppare FastSkillRetrieval

## Percorsi

| Percorso | Ruolo |
|---|---|
| `src/fastskillretrieval/` | Prodotto Python. In `assets/` gli hook Node e la mod TypeScript |
| `tests/` | pytest, più i test Node diretti `*.test.cjs` |
| `scripts/` | Valutazioni, benchmark e verifiche manuali |
| `schemas/` | Contratti JSON pubblici |
| `docs/experiments/` | Esperimenti storici. Non si riscrivono |
| `doc/` | Guide utente e rapporti precedenti |
| `.icm/`, `.work/`, `.caronte/` | Stato locale ignorato da Git |

## Comandi

```bash
uv sync --frozen --extra dev --extra compound --python 3.13
uv run --no-sync python -m pytest -q tests/test_prompt_hook.py   # test mirato
node --test tests/fsr-hook.test.cjs                               # test Node mirato
uv run --no-sync ruff check <file>
```

## Convenzioni

- Un solo autore scrivibile per worktree. Selezione e valutatore non cambiano nella stessa PR.
- Il replay storico gira in un clone isolato alla revisione 0.4.2, mai nel checkout di sviluppo.
- La copia di FSR usata da Caronte (`.caronte/.fsr`) non è il codice in sviluppo. Una misura che la risolve è nulla.
- La suite va eseguita come utente normale. Da root nove test di migrazione falliscono, perché root scavalca la sola lettura su cui si basa la protezione del backup. FSR in quel caso rifiuta la migrazione.
- I prompt degli utenti e lo stato personale non entrano in Git.
