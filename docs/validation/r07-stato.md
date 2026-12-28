# R07: stato delle voci e dei criteri

Misure del 28 dicembre 2026 sul ramo `r07`, base `f8183fc`, Linux, Python 3.13, Node 24. Stati: **provato** (eseguito), **non provato** (eseguibile, non eseguito o solo in parte), **aperto** (manca un dato, una decisione o una correzione). **La release non è accettata.**

## Voci di R07 (piano, § 10)

| Voce | Stato | Prova o motivo |
|---|---|---|
| Qualità reale (N contro L3) | aperto | nessuna sessione né pilota: [R06](r06-pilota.md) |
| Soglie R02 per lingua, p95, 20% | aperto | vedi la tabella sotto |
| Catalogo ICM, AC-01–AC-06 | non provato | misure D0–D4 in [R03b](r03b-catalogo.md), catalogo spento; AC-06 (client reale) aperto |
| Compatibilità in cartelle temporanee | provato | `tests/test_upgrade_compatibility.py`, Claude e Codex separati; passa anche con Node 22.16, 22.17, 22.18 |
| Prova con la 0.4.2 estratta da `a7e1d30` | provato | vedi sotto |
| Claude e Codex reali in profili separati | aperto | nessun client avviato |
| Risposta MCP | provato | `verify_mcp.py`: ok, 8 strumenti; `verify_registry_mcp.py`: ok, 10 strumenti |
| Pacchetto | provato | `uv build`, `verify_package.py --install`: 14 asset, installa, reinstalla, rimuove |
| Versione e promozione | provato in locale | `tests/test_version_promotion.py`, `uv lock --check` dopo `--set 1.0.0` su una copia; versione non cambiata |
| CI sul commit finale | aperto | nessun push; Windows da CI |
| Tag e digest del pacchetto | aperto | [procedura](../icm/release/promozione.md), serve il proprietario |
| PR di ritorno in Caronte | aperto | solo dopo l'accettazione |
| Decisione firmata | aperto | del proprietario |
| README e guida italiana | provato | solo i profili eseguiti; link relativi controllati |
| Guida d'avvio inglese | aperto | non esiste nel repository |

## Criteri di [accettazione.md](../icm/release/accettazione.md)

| Misura | IT | EN | Stato |
|---|---|---|---|
| Singole, prima posizione (≥75% su 200) | 26/37, sviluppo | 22/23, sviluppo | aperto: set cieco assente; IT sotto soglia sullo sviluppo (70,3%) |
| Singole, prime tre (≥90% su 200) | 26/37 = 70,3%, sviluppo | 22/23, sviluppo | aperto; IT sotto soglia sullo sviluppo |
| Composte complete (≥80% su 100) | 20/21, sviluppo; nuove 9/12 | 20/20, sviluppo; nuove 10/12 | aperto |
| Negativi con suggerimento (≤5% di 200) | 1/28, sviluppo | 1/22, sviluppo | aperto: campione insufficiente |
| Latenza p95 ≤150 ms, 1.000 richieste per piattaforma | | | non provato: solo tempi su macchina carica in [R04](r04-richieste-composte.md), 152-155 ms sulle composte nuove |
| Riduzione dell'input totale ≥20% | | | aperto: nessuna telemetria reale |
| Non inferiorità dei task, margine 2 punti | | | aperto |
| Perdita di dati | | | nessuna nelle prove di aggiornamento |
| Contaminazione tra progetti | | | **aperto, blocca il rilascio** (sotto) |
| Blocco del prompt | | | non provato in sessioni reali |

## Prova con la vera 0.4.2 (fuori dai test)

Per ciascun client, home temporanea con spazi e caratteri Unicode: installazione 0.4.2, aggiornamento, ritorno, nuovo aggiornamento, disinstallazione.

| Controllo | Esito |
|---|---|
| Nuovo hook sull'indice 0.4.2, prima di `init-index` | legge |
| Primo `init-index` dopo l'aggiornamento | ricostruisce, ID della risorsa invariato |
| `rollback-index` subito dopo l'aggiornamento | `no_previous_generation`; riesce dopo la seconda costruzione |
| Reinstallazione | configurazione identica byte per byte |
| Hook e `init-index` 0.4.2 dopo il ritorno | funzionano |
| Nuovo aggiornamento senza `init-index` | il nuovo hook legge l'ultima generazione di prima del ritorno |
| Disinstallazione | resta solo la configurazione estranea; `~/.fsr/hooks` vuota |
| Casi di learning (Claude) | conservati; la 0.4.2 riprende a raccoglierli senza `FSR_LEARNING_MODE` |

La fixture dei test usa l'hook 0.4.2 identico byte per byte, le due tabelle di un indice costruito da quella versione, le voci scritte dal suo installer e lo schema del learning.

## Rischi e limiti aperti

1. **Indice unico per client.** L'hook non guarda la cartella della sessione: dopo `init-index` nel progetto A, una sessione nel progetto B riceve anche i testi di A. Presente già nella 0.4.2. `accettazione.md` dice che la contaminazione impedisce il rilascio: serve una correzione o una decisione del proprietario. Prova: `test_shared_home_serves_the_last_indexed_project_known_limit`.
2. **Codex da solo** non riceve `fsr-coding-taxonomy.cjs` né `fsr-intent.cjs`: scelta per tipo e per due azioni restano inattive. Con Claude Code sullo stesso `FSR_HOME` si attivano, quindi i due profili Codex danno risultati diversi. Le misure di R03 e R04 non valgono per Codex da solo.
3. **Run di versione in coda.** Un push precedente alla promozione, elaborato dopo, aggiunge una patch sopra di essa.
4. **Disinstallazione 0.4.2 dopo un ritorno** lascia `fsr-clauses.cjs` e `fsr-directory.cjs`.
