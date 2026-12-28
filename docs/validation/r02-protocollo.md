# R02, protocollo di misura v2

Decisioni fissate il 28 dicembre 2026, prima di qualunque misura con il nuovo valutatore.

- **Partizioni.** `dev` per sviluppare, `pilot` per dimensionare, `blind` per la prova finale. La famiglia si assegna prima della traduzione e resta in una sola partizione.
- **I 151 casi storici sono `dev`.** Ogni caso riceve una famiglia provvisoria propria. Le parentele semantiche non sono state annotate, quindi gli intervalli su questo set sono indicativi.
- **Metrica primaria di R03b.** Prima posizione sulle richieste singole, per lingua. Varianti D0–D4 come nel piano § 6.1.4.
- **Soglie.** Quelle di [accettazione.md](../icm/release/accettazione.md). Minimi per l'esito finale: 200 singole, 100 composte, 200 negativi per lingua.
- **Set cieco.** Non esiste ancora. Richiede prompt autorizzati e due revisori umani che concordino gli attesi prima delle predizioni. Le etichette prodotte da un modello non sostituiscono i revisori.
- **Prima della prova cieca** si congelano impronte di casi, indice, selettore, modello d'intento, configurazione, dipendenze e valutatore.
