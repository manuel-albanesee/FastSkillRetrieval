# R00, baseline 0.4.2

28 dicembre 2026, Linux, Python 3.13.18, Node 24.24.0. Revisione FSR `a7e1d3063d35fd8d802b85e801c76ab85aec8a4a`, uguale a quella del piano.

**Esito: comportamento riprodotto.** Il verificatore ICM ha dato `pass`. Metriche, candidati, percorso e decisioni coincidono con il riferimento sui 151 casi. Indice da 590 risorse, 399 skill, 87 agent, 104 comandi, nessuno scarto. P95 di 103,7 ms su 151 processi, provvisorio e legato alla macchina.

## Verifiche

| Controllo | Esito |
|---|---|
| Integrità del pacchetto, 8 file | superato |
| Revisioni dei quattro cataloghi | verificate con Git |
| `icm.cjs gate` e `check` del replay | pronto, pass |
| Suite Python, 505 raccolti | 504 superati, 1 saltato (MAX_PATH, solo Windows), vedi nota |
| Copertura Python con rami | 80% |
| Installazione Caronte `a7444ee`, clone di prova | `verified: true` |
| Controlli formali Caronte | Z3 verificato, modalità osservativa, policy host assente |

**Nota sulla suite.** Nessuna singola esecuzione è interamente verde. Da root falliscono nove test di `test_registry_migrations.py`: root scavalca la sola lettura e FSR rifiuta la migrazione con `backup_protection_unavailable`. Da utente normale passano. Lì fallisce solo `test_interfaces.py`, perché la cartella `.work` del laboratorio appartiene a root, e da root passa. Le due cause sono dell'ambiente. Il totale unisce le due esecuzioni.

## Runtime Node

Il minimo dichiarato, 22.5, non funziona. Prova locale dell'hook e di FTS5: 22.5 e 22.12 non hanno `node:sqlite` senza opzione, 22.13, 22.14, 22.15 e 23.11 non hanno FTS5, 22.16, 22.17, 22.18 e 24.24 funzionano. Con un runtime inadatto l'hook tace. La correzione è in [runtime-node-verificato.md](../requisiti/runtime-node-verificato.md).

## Controlli non disponibili

| Controllo | Effetto |
|---|---|
| Hook Caronte nella sessione di lavoro | GateGuard e validatore dei brief non intercettano i comandi. Piani, ricevute, gate e check si usano da riga di comando |
| TLA+, manca Java 11 riconosciuto dal kit | Il gate TLA+ non è eseguito. Serve per R05 |
| Isolamento dei worker | Non attivo, come da impostazione predefinita |
| Windows | Nessuna misura |
| Sessione reale Claude o Codex, telemetria | Nessuna misura di utilizzo, token o costo |

Il pass attesta la sola riproducibilità. Non qualifica la versione.
