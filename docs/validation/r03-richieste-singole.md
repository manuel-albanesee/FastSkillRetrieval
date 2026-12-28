# R03: richieste singole, le due leve rimaste

Misure sul solo insieme di sviluppo `evaluations/release-v2/dev.json` (151 casi, catalogo di 590 risorse, nessun errore di esecuzione).

## Regola di promozione
Una variante passa se in una lingua migliorano top1 o top3, se nell'altra non peggiora nulla, se non aumentano i falsi positivi (FP) né i nomi fuori etichetta per caso (rumore), e se nessun caso prima corretto si perde.

## Che cosa è stato adottato
- **A, ammissione con evidenza.** La richiesta chiede un solo tipo e una risorsa di quel tipo è sostenuta da tecnologia e azione, oppure il titolo nomina una delle due: va al primo posto anche sotto la soglia di punteggio. Solo nome e descrizione. `FSR_TYPE_MODE=off` la spegne.
- **B, limite di frequenza 0.05 sui termini tradotti.** Un termine inglese aggiunto dalla traduzione che compare in più del 5% del catalogo non si usa. Fino a 20 righe resta sempre (cataloghi piccoli). `FSR_EXPAND=base` o `FSR_EXPAND_MAX_DF=0` lo spengono.
- **Parole nuove IT->EN: non adottate.** Con la leva A attiva non aggiungono nulla a top1 e top3 in nessuna lingua.

## Varianti provate (singole su 37 IT e 23 EN; composte su 21 e 20; FP su 28 e 22)
| Variante | IT top1/top3 | IT comp | IT FP | IT rumore | EN top1/top3 | EN comp | EN FP | EN rumore | Esito |
|---|---|---|---|---|---|---|---|---|---|
| base | 18/18 | 4 | 1 | 1.221 | 19/19 | 6 | 1 | 1.185 | riferimento |
| A: tecnologia e azione | 24/24 | 4 | 1 | 1.163 | 20/20 | 6 | 1 | 1.154 | passa, superata |
| **A: anche titolo esatto** | 25/25 | 4 | 1 | 1.163 | 22/22 | 6 | 1 | 1.138 | **adottata** |
| A: anche senza tipo chiesto | 24/24 | 5 | 1 | 1.151 | 20/20 | 6 | 1 | 1.123 | no: perde en compound:15 |
| B: 96 voci, 13 gruppi | 20/22 | 5 | 1 | 1.291 | 19/20 | 6 | 1 | 1.200 | no: rumore, 2 casi persi |
| B: solo i 6 gruppi senza rumore | 19/19 | 4 | 1 | 1.186 | 19/19 | 6 | 1 | 1.185 | passa da sola, nulla dopo A |
| 6 gruppi + limite 0.05 | 20/20 | 4 | 1 | 0.965 | 19/19 | 6 | 1 | 1.169 | vedi A+ |
| 6 gruppi + limite 0.1 | 19/19 | 4 | 1 | 1.058 | 19/19 | 6 | 1 | 1.169 | scartata |
| 6 gruppi + limite 0.2 | 19/19 | 4 | 1 | 1.174 | 19/19 | 6 | 1 | 1.185 | scartata |
| solo limite 0.1 | 18/18 | 4 | 1 | 1.093 | 19/19 | 6 | 1 | 1.169 | no: nessun guadagno |
| A + 6 gruppi | 25/25 | 4 | 1 | 1.140 | 22/22 | 6 | 1 | 1.138 | gruppi non promossi |
| A + 6 gruppi + limite 0.05 | 26/26 | 4 | 1 | 0.919 | 22/22 | 6 | 1 | 1.123 | gruppi non promossi |
| **A + limite 0.05 (codice finale)** | 26/26 | 4 | 1 | 0.942 | 22/22 | 6 | 1 | 1.123 | **adottata** |

Ablazione, ogni gruppo da solo. Tolti perché aumentano il rumore: database, api, rete, documentazione (perde anche it cases:22 ed en cases:40), test, tempo, processo (perde it cases:1). Senza rumore in più: accessibilita, prestazioni, versioni, interfaccia, sicurezza, contenuti. La lista per categorie è stata fissata prima di leggere i risultati caso per caso.

## Casi (codice finale contro base)
- Migliorati, IT: cases:5, 7, 8, 11, 18; confirmation:4; compound:11, 12.
- Migliorati, EN: cases:17; confirmation:28; compound:22.
- Peggiorati: nessuno. Le composte complete non cambiano di numero.
- Corpi non attesi iniettati: IT da 21 a 11, EN 33 invariati.
- Con `FSR_TYPE_MODE=off` e `FSR_EXPAND=base` i nomi mostrati sono identici a quelli di prima, su tutti i casi.

## Traguardi di release
| Traguardo | IT | EN | Stato |
|---|---|---|---|
| top1 almeno 75% | 70,3% (26/37) | 95,7% (22/23) | **IT non raggiunto** |
| top3 almeno 90% | 70,3% | 95,7% | **IT non raggiunto** |
| composte almeno 80% | 19,0% (4/21) | 30,0% (6/20) | **non raggiunto, né IT né EN** |
| FP al massimo 5% | 3,6% (1/28) | 4,5% (1/22) | sotto il limite solo come stima puntuale |

## Limiti
- Il corpus di sviluppo è già stato consultato e non c'è nessuna prova cieca: i numeri sono ottimistici. EN 95,7% non dimostra il traguardo.
- Campioni piccoli (il protocollo finale chiede 200 singole per lingua): gli intervalli sono larghi.
- Il valore 0.05 è il migliore di tre ed è il più basso provato; il minimo di 20 righe non è misurato (su 590 righe non interviene). Serve una prova su cataloghi di altre dimensioni.
- `FSR_TYPE_MODE=off` da solo non ripristina più la 0.4.2 sui cataloghi grandi: serve anche `FSR_EXPAND=base`.
- I tempi non sono confrontabili: la macchina aveva altri lavori in parallelo.
