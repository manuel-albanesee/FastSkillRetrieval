# R07: stato delle voci e dei criteri

Stato al 28 dicembre 2026, ramo `claude/project-thread-thjl7y`, commit `c845212`, [PR 12](https://github.com/manuel-albanesee/FastSkillRetrieval/pull/12) in bozza. Le prove locali sulla 0.4.2, MCP e pacchetto vengono dal ramo `r07`, base `f8183fc` (Linux, Python 3.13, Node 24). Il verdetto per client e lingua è in [qualità finale](qualita-finale.md). Stati: **provato** (eseguito), **non provato** (eseguibile, non eseguito o solo in parte), **aperto** (manca un dato, una decisione o una correzione). La correzione dell'isolamento tra progetti è inclusa nel commit. **La release non è accettata.**

## Voci di R07 (piano, § 10)

| Voce | Stato | Prova o motivo |
|---|---|---|
| Qualità reale (N contro L3) | aperto | nessuna sessione né pilota: [R06](r06-pilota.md) |
| Soglie R02 per lingua, p95, 20% | aperto | vedi la tabella sotto |
| Catalogo ICM, AC-01–AC-06 | non provato | misure D0–D4 con 590 schede in [R03b](r03b-catalogo.md): nessun vantaggio, catalogo spento; AC-06 (client reale) aperto |
| Compatibilità in cartelle temporanee | provato | `tests/test_upgrade_compatibility.py`, Claude e Codex separati; passa anche con Node 22.16, 22.17, 22.18 |
| Prova con la 0.4.2 estratta da `a7e1d30` | provato | vedi sotto |
| Claude e Codex reali in profili separati | aperto | nessun client avviato |
| Risposta MCP | provato | `verify_mcp.py`: ok, 8 strumenti; `verify_registry_mcp.py`: ok, 10 strumenti |
| Pacchetto | provato | `uv build`, `verify_package.py --install`: 14 asset, installa, reinstalla, rimuove |
| Versione e promozione | provato in locale | `tests/test_version_promotion.py`, `uv lock --check` dopo `--set 1.0.0` su una copia; versione non cambiata |
| Push e PR | provato | autorizzati e fatti; [PR 12](https://github.com/manuel-albanesee/FastSkillRetrieval/pull/12) in bozza; nessun merge, tag, release o spesa |
| CI sul commit `c845212` | provato | verde su Ubuntu e Windows, Node 22.16.0 e 24, installazione base, quality |
| Suite locale Linux | provato | 946 test Python passati, 1 saltato (solo Windows); 123 test Node; ruff gate 0 nuovi (290 contro 305); copertura 85% |
| Qualità del codice | provato, con debito aperto | crapper, dryer e mutator in [qualità finale](qualita-finale.md) |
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
| Latenza p95 ≤150 ms, 1.000 richieste per piattaforma | | | provato su runner CI condivisi (4 CPU, Node 24, 590 risorse, 0 errori), p50/p95/p99: Linux singole 40/58/64 ms, multi-turno 40/58/64 ms; Windows singole 56/79/120 ms, multi-turno 53/69/78 ms; macchina di un utente aperta |
| Riduzione dell'input totale ≥20% | | | aperto: nessuna telemetria reale |
| Non inferiorità dei task, margine 2 punti | | | aperto |
| Perdita di dati | | | nessuna nelle prove di aggiornamento |
| Contaminazione tra progetti | | | corretta e provata (`tests/test_project_isolation.py`, Claude e Codex), CI verde su Ubuntu e Windows; nessuna sessione reale |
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

1. **Indice unico per client.** Le risorse visibili solo al progetto indicizzato non escono più da quel progetto ([requisito](../requisiti/isolamento-tra-progetti.md)). Restano: le risorse di un altro progetto compaiono solo dopo `init-index` lì; un indice costruito prima della correzione si comporta come prima finché non viene ricostruito; chi legge l'indice senza l'hook (kit, CLI, hook 0.4.2 dopo un ritorno) vede tutto; il confronto dei percorsi è provato su Windows solo dai test della CI e non è provato su macOS.
2. **Codex da solo** non riceve `fsr-coding-taxonomy.cjs` né `fsr-intent.cjs`: scelta per tipo e per due azioni restano inattive. Con Claude Code sullo stesso `FSR_HOME` si attivano, quindi i due profili Codex danno risultati diversi. Le misure di R03 e R04 non valgono per Codex da solo.
3. **Run di versione in coda.** Un push precedente alla promozione, elaborato dopo, aggiunge una patch sopra di essa.
4. **Disinstallazione 0.4.2 dopo un ritorno** lascia `fsr-clauses.cjs` e `fsr-directory.cjs`.
