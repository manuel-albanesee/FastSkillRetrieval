# R06 · Latenza dell'hook

Obiettivo: almeno 25% in meno sul p95 locale, con uscita identica. Misura a coppie (stesso prompt, hook di `f8183fc` e nuovo alternati), processi reali, 151 prompt di `dev.json`, indice di 590 risorse, apprendimento spento, senza ID di sessione.

| Node | coppie | p50 prima → dopo | p95 prima → dopo | differenza mediana |
|---|---|---|---|---|
| 24.24.0 | 1.057 | 114,6 → 83,9 ms | 139,2 → 103,5 ms (-26%) | -32,8 ms |
| 22.16.0 | 755 | 122,7 → 90,9 ms | 146,1 → 108,5 ms (-26%) | -35,3 ms |

Uscita intera identica byte per byte: 151 casi più 91 del bench, 20 configurazioni (modi off, shadow e apply, clausole, catalogo cartelle, candidati), anche da processi reali. L'indice di prova non ha la tabella del catalogo cartelle: quella via è coperta dai test.

## Profilo (media per processo, Node 24, una corsa sui 151 prompt)

| Voce | prima | dopo |
|---|---|---|
| Durata del processo, da avvio di Node a uscita | 116 ms | 77 ms |
| `clearlyNonOperative` (compilazione delle regex, profilo CPU) | 25 ms | 2,5 ms |
| Caricamento della tassonomia | 12,6 ms | 5,4 ms |
| Lettura del modello d'intento | 10,6 ms | 9,7 ms (invariata) |
| Query BM25 / probe per termine | 4,7 / 3,2 ms | 5,0 / 0,6 ms |

## Interventi adottati (guadagno a coppie, Node 24)

1. Le regex di `clearlyNonOperative` si usano solo se il prompt comincia come una richiesta non operativa; il lookahead di `CLAUSE` è scritto una volta. Mediana -24,8 ms.
2. Digest del vocabolario (e `node:crypto`) solo quando si filtra per faccette. Mediana -4,1 ms.
3. Regex del contesto Go solo se il testo contiene "go". Mediana -3,1 ms.
4. Una query per termine invece di un probe per termine e candidato. Mediana -1,5 ms; -5,2 ms sul 15% di prompt più lenti e -4,1 ms sul p95. Su cataloghi molto grandi non è stata misurata.

## Scartati o rimandati

- Memoria delle query BM25 ripetute nello stesso evento: -0,6 ms di mediana, -1,7 sul p95, -2,9 sul 15% più lento; troppo poco per il codice che aggiunge.
- Modello d'intento (838 KB, circa 3 ms di lettura e 8 di `JSON.parse`): resta la voce più grossa. Ridurla chiede un formato diverso dell'asset, generato fuori dall'hook. Da decidere a parte.
- Nessuna cache su disco, nessun processo persistente, nessun calcolo spostato nell'indicizzazione.

## Condizioni e limiti

Xeon 2,10 GHz, 4 core, 15 GB, Linux 6.18; carico medio tra 0,9 e 1,3 nella misura finale, con altri lavori in parallelo. Solo Linux, cache del file system calda. Questi numeri confrontano vecchio e nuovo, non certificano la soglia di rilascio: la corsa da 1.000 richieste per serie con `scripts/latency_bench.cjs`, a macchina libera, la farà il coordinatore. Windows resta da misurare.
