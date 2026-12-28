# R06: sonda e pilota

Stato: protocollo preparato offline. Nessuna sessione eseguita, nessun risparmio dichiarato.

## Serve il sì del proprietario

- Sessioni a pagamento: modello, effort, versione del client e tetto di spesa.
- Credenziali nei profili di prova separati.
- Installare un OpenTelemetry Collector con esportatore su file (non è nel repository).
- Sospensione di altri lavori sulla macchina durante le prove di latenza.

## Preparazione

1. Un profilo per braccio (N, L0, L1, L2, L3): HOME e FSR_HOME propri, stessi agent, skill, permessi, cwd e istruzioni. Spenti learning e compattazione automatica.
2. L0 e L2: `fastskillretrieval install --no-agent-listing`. L1 e L3: `fastskillretrieval install`. N: niente installazione. L0 e L1 con `FSR_MODE=off`, L2 e L3 con `FSR_MODE=inject`.
3. Collector locale: ricevitore OTLP HTTP su 127.0.0.1:4318, esportatore su file. Lo schema JSON del file va controllato sulla prima sessione.
4. Variabili per ogni sessione, con un `fsr.run_id` nuovo ogni volta:

```sh
CLAUDE_CODE_ENABLE_TELEMETRY=1
OTEL_METRICS_EXPORTER=otlp
OTEL_LOGS_EXPORTER=none
OTEL_EXPORTER_OTLP_PROTOCOL=http/json
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318
OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE=delta
OTEL_METRIC_EXPORT_INTERVAL=5000
OTEL_RESOURCE_ATTRIBUTES=fsr.run_id=ID
```

## Controlli prima di contare

- Mod attivo (L1, L3): `FSR_HOME/mods/fsr-agent-listing/listing.jsonl` ha una riga nuova con `chars_after` minore di `chars_before`. In L0, L2 e N non ne compare nessuna.
- Hook: testo previsto in L2 e L3, niente in L0 e L1.
- In una sessione di controllo a parte, una delega per nome riesce in ogni braccio, anche per un agent tolto dall'elenco.
- Prima sessione reale: esistono i tre tipi di input anche a zero, `query_source` per i subagent, `fsr.run_id` sui punti, flush all'uscita. Se manca qualcosa il run resta indeterminato.

## Sonda (10 coppie, L0 e L1 alternati)

1. Prompt neutro, risposta minima, una richiesta principale, senza strumenti né deleghe.
2. Ripetere con 0, 20 e tutti gli agent esterni, a skill invariate, poi con una descrizione sintetica più lunga a numero di agent costante.
3. Sessioni: 3 taglie x 10 coppie x 2 = 60, più 20 per la descrizione lunga, più 5 di controllo delega: circa 85.

## Pilota

1. Fissare prima 30 task per lingua, famiglie e prova di successo. Comprendere casi senza strumenti, semplici, composti, multi-turno, deleghe e ripetizioni.
2. Sottoinsieme per stimare il costo: 5 task per lingua, 1 ripetizione, 5 bracci = 50 sessioni. Poi il proprietario conferma il tetto.
3. Completo: 30 x 2 lingue x 3 ripetizioni = 180 sessioni per braccio; 360 per N e L3, 900 con tutti i bracci. Ordine casuale per famiglia; cache fredda e riuso separati.
4. `telemetry_complete` è vero solo se il processo è uscito normalmente, senza lavori in background, dopo l'ultimo invio.
5. Analisi: `python scripts/usage_report.py --telemetry metrics.jsonl --observations osservazioni.json`. Ogni osservazione ha task, family, language, arm, repetition, run_id, success, telemetry_complete.

Con 30 famiglie per lingua e nessuna perdita osservata la qualità resta indeterminata: ne servono 150 (regola del tre sul margine di 2 punti). Il pilota serve a misurare varianza e costo, non a chiudere il requisito.

## Latenza

Macchina libera, Linux e Windows: `node scripts/latency_bench.cjs --home FSR_HOME --out r.json` (1.000 richieste per serie; `--block i/4` e poi `--merge` per dividere). Un run non valido non ha percentili.
