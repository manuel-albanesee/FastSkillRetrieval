# Catalogo a cartelle

Schede di riferimento → lettura e validazione → risoluzione sulle definizioni installate → tabella `fsr_directory_facets` nella generazione in costruzione. Codice in `src/fastskillretrieval/directory_catalog.py`, schema in `schemas/directory-catalog-v1.schema.json`, catalogo distribuito in `fsr-catalog/`. Il recupero (PR05c) usa la tabella solo con `FSR_DIRECTORY_MODE` diverso da `off`, il predefinito: vedi [recupero](recupero.md).

## Catalogo

`dominio/tecnologia/attività|general/skills|agents|commands/nome.tipo.md`. Tecnologia e attività vengono dal vocabolario condiviso (`golang`, non `go`). La scheda ha solo front matter: `schema`, `id`, `mode: reference`, `source {origin, kind, name}`, `aliases {it, en}`, facoltativi `exclude`, `related`, `proposed`. L'identità è origine, tipo e nome, mai la chiave di staging.

Il front matter semplice è letto con libyaml (`CSafeLoader`, se presente); tutto il resto con `SafeLoader`, così l'insieme accettato non cambia.

`CONTEXT.md` di cartella: solo `concept` (cartelle tecnologia e attività), `aliases`, `exclude`, `scope`; la prosa è ignorata. Gli alias si ereditano dalla radice verso la scheda; `exclude` di una cartella o della scheda toglie quelli ereditati.

## Quale catalogo entra in quale indice

1. `FSR_CATALOG_DIR`, se impostata: scelta esplicita dell'utente.
2. `<progetto>/fsr-catalog/`, solo se `FSR_HOME` sta dentro il progetto (indice locale, per esempio `--distilled`). Un `FSR_HOME` condiviso è letto anche dagli altri progetti: lì il catalogo di progetto è ignorato con nota `project_catalog_ignored_in_shared_index`.
3. Altrimenti il catalogo distribuito: nel wheel è il pacchetto dati `fastskillretrieval.fsr_catalog`, dal sorgente è `fsr-catalog/`.

La compilazione non dipende dal client: anche l'indice Codex riceve la tabella se delle schede risolvono, pur non avendo le faccette.

## Tabella

`fsr_directory_facets(card_id, name, path, dimension, concept, provenance, revision)`; chiave `(card_id, dimension, concept, provenance)`, indici `(dimension, concept)`, `(card_id)`, `(name, dimension)`.

| Colonna | Valore |
|---|---|
| `name` | chiave di staging, come in `capabilities.name` |
| `dimension` | `technology`, `activity` (assente per `general`), `kind`, `alias`, `exclude` |
| `concept` | concetto del vocabolario, tipo, oppure alias in minuscolo a parole separate da spazio (`go mod`) |
| `provenance` | `own` (scheda) o `inherited` (cartella) |
| `revision` | 16 esadecimali di scheda e contratti antenati |

Senza schede risolte la tabella non esiste: il lettore usa il percorso precedente.

## Esclusioni e diagnosi

La scheda resta fuori, con un motivo nel riepilogo (`catalog.diagnostics`): front matter o campi non validi, percorso o nome non ammesso, nome riservato Windows, collisione maiuscole/minuscole, link, file oltre 16 KiB, tipo discorde, sorgente mancante o ambigua, seconda scheda sulla stessa sorgente (vale la prima in ordine di percorso), id duplicato, ciclo tra `related`, contratto non valido sopra la scheda, `proposed: true`. Oltre 2000 file il catalogo intero è `invalid`. In ogni caso l'indice base si costruisce.

La firma dell'indice include percorsi, digest di schede e contratti, versione dello schema e del vocabolario; vale anche per l'indice distillato e quindi per quello composto che contiene.

## Comandi

`fastskillretrieval catalog inventory|validate|diff|sync [--catalog DIR] [--project DIR] [--agent claude|codex]`. `diff` mostra che cosa farebbe `sync`. Solo `sync --write` scrive: schede `proposed: true` nuove e `inventory.lock.json` (impronte per segnalare aggiunte, rimozioni, cambi e rinomine). I file esistenti non vengono modificati. Una proposta si approva togliendo `proposed` e completando gli alias.

## Laboratorio

`directory_catalog.lab_variant(cards, "D1"|"D4", seed)` più `write_table(db, ...)` producono la variante piatta e quella a percorsi riassegnati (stesso tipo, seme fisso). D2 è la tabella normale. Non sono esposte dalla CLI.

## Verifica

`tests/test_directory_catalog.py`.
