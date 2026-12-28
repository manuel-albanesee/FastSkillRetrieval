# Avvio di FastSkillRetrieval 1.0 con Caronte

## Per Manuel

Estrai la cartella FSR-1.0 dentro `plans/` del repository FastSkillRetrieval. Verifica che il percorso risultante sia `plans/FSR-1.0/AVVIO.md`. Se la cartella esiste già, tieni separate le copie. Avvia `caronte start` dalla radice del progetto con Caronte installato. Incolla questa istruzione nella chat di Caronte.

> Leggi plans/FSR-1.0/AVVIO.md e segui il mandato per Caronte. Parti da R00 e gestisci il piano fino alla candidatura 1.0 rispettando le verifiche di ogni fase.

Il pacchetto contiene il piano aggiornato e tutti i file del kit di replay già estratti. Non serve recuperare il vecchio ZIP. I sorgenti del prodotto, Caronte, gli ambienti e le dipendenze esterne restano separati. La verifica iniziale richiede accesso ai repository indicati nella guida del replay oppure copie locali delle stesse revisioni.

## Mandato per Caronte

Leggi integralmente [il piano di sviluppo](FSR-Piano-1.0-Caronte-ICM.md) e [le istruzioni per la baseline](PREPARAZIONE-R00.md). Usa questo pacchetto come riferimento di progetto. Conserva gli originali, comprese le evidenze. Tutte le attività descritte sono da pianificare o eseguire, tranne le misure esplicitamente riportate come storiche.

1. Rileva lo stato del worktree, le modifiche locali, la revisione del progetto e le istruzioni attive. Confronta il codice con la revisione del piano. Conserva il lavoro preesistente. Se la revisione differisce, prepara una misura separata del codice corrente. Non riportare il ramo di sviluppo alla vecchia revisione.
2. Verifica l'installazione di Caronte e i controlli disponibili secondo il § 3.1 del piano. Distingui la copia FSR usata dal coordinatore da quella in sviluppo. Registra eventuali controlli indisponibili e il loro impatto.
3. Per R00 usa esplicitamente icm-architect in modalità Restructure e System Map. Predisponi inventario, mappa d'impatto e contratti con una prima modifica additiva. Preserva routing e percorsi pubblici. Progetta il catalogo di R03b senza intervenire ancora sul ranking.
4. Usa sviluppo-icm e architetto-icm per trasformare R00, R01, R02, R03, R03b, R04, R05, R06 e R07 in fasi eseguibili. Definisci requisiti, dipendenze, file di ingresso e uscita, comandi verificabili, criteri di arresto e rollback. Genera i manifest progressivamente sul codice reale. Tieni il manifest di replay separato da quello di sviluppo.
5. Riproduci la baseline in un laboratorio isolato seguendo PREPARAZIONE-R00.md. Verifica il risultato prima di modificare il retrieval. Il pass del replay copre una sola parte di R00. Prosegui con la caratterizzazione del codice e la CI di R01. Se le predizioni cambiano, diagnostica la differenza prima di accettare la fase.
6. Applica i controlli di consegna descritti nel piano. Verifica stato ICM a ogni ripresa, gate prima della fase e check dopo la revisione. Conserva prove fresche, diff, test mirati, esito separato della suite completa e un handoff con il prossimo passo. Correggi i problemi verificabili nel perimetro autorizzato. Avanza solo se le dipendenze sono valide.
7. Mantieni i target definiti prima dei benchmark. Separa le misure di contesto da quelle di utilizzo effettivo e da quelle di costo. Nessuna certificazione di risparmio senza telemetria adeguata. Mantieni espliciti i risultati inconcludenti.
8. Chiedi una decisione per operazioni irreversibili, spese esterne, pubblicazioni e impedimenti che richiedono l'intervento del proprietario. Non fare push, merge, tag o release senza autorizzazione. Rispetta eventuali approvazioni richieste dalla configurazione attiva. Non dichiarare completate le fasi ancora aperte.

Alla prima consegna riporta il confronto tra piano e repository, il percorso del manifest creato, l'esito delle verifiche R00 e il primo punto di ripresa. Alla consegna finale fornisci un verdetto motivato per client e lingua con riferimenti alle evidenze.
