# Installazione e rimozione

Pacchetto → hook in `<FSR_HOME>/hooks` → voci nelle impostazioni del client. Codice in `src/fastskillretrieval/install_agent.py`.

1. `install` copia `fsr-hook.cjs`. Per Claude copia anche `CLAUDE_HOOK_ASSETS`, profili, comandi e la mod `fsr-agent-listing`. Codex riceve solo l'hook.
2. Le voci proprie si riconoscono da `fsr-hook.cjs`. Le altre restano.
3. Al primo salvataggio crea `<file>.fsr-backup`.
4. `uninstall` toglie le proprie voci, i comandi e gli asset. Indici e dati di learning restano.

**Invarianti.** Reinstallare dà lo stesso risultato. Le impostazioni altrui non cambiano. `config.json` della mod sopravvive.

**Difetto da caratterizzare in R01.** `uninstall("codex")` elimina anche `mods/fsr-agent-listing`, che appartiene a Claude, lasciando in `settings.json` un percorso inesistente.
