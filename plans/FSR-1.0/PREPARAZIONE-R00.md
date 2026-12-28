# Replay di riferimento 0.4.2

Eseguire in un nuovo clone isolato di FastSkillRetrieval con HEAD a `a7e1d3063d35fd8d802b85e801c76ab85aec8a4a`. Non eseguire nel checkout di sviluppo. Per questa prova usare Git, uv, Python 3.13, Node 24 e un runtime Caronte compatibile. Il runtime usato per il controllo era Caronte `a7444ee3a891988853948f10fa59d083588ee4ca`. La revisione storica di Caronte usata come sorgente del catalogo è diversa.

1. Copiare dalla cartella `replay/` le due cartelle `icm-fsr/` ed `evidenze/` direttamente nella radice del laboratorio. Non copiare il contenitore replay. Non sovrascrivere file esistenti. Conservare separatamente il piano e gli output del run.
2. Predisporre il runtime di routing nella radice del laboratorio. Verificare che `.claude/routing/icm.cjs` appartenga alla revisione prevista. Impostare CLAUDE_PROJECT_DIR sul laboratorio o rimuoverla dal processo di prova. Controllare i comandi del manifest prima di eseguirli.
3. Preparare le quattro sorgenti del catalogo alle revisioni qui indicate, come da `docs/experiments/data/retrieval-it-recheck/README.md` del clone FSR. Sono dati per l'indice, senza necessità di eseguire gli script dei plugin. Verificare gli SHA con Git.

| Percorso nel laboratorio | Sorgente | Commit |
|---|---|---|
| `.work/ECC` | [affaan-m/ECC](https://github.com/affaan-m/ECC) | `4adeee6732a12d1540f49a4d50a38ce8c97f9a53` |
| `.work/Caronte` | [manuel-albanesee/Caronte](https://github.com/manuel-albanesee/Caronte) | `962cbd683fc4b36e70ea09bde39719d94016253b` |
| `.work/vercel-plugin` | [vercel/vercel-plugin](https://github.com/vercel/vercel-plugin) | `49939fcb8bf48f36c1228c46e4ed8131451cd2f5` |
| `.work/cloudflare-skills` | [cloudflare/skills](https://github.com/cloudflare/skills) | `ff191de7d903788eceaf516a514ae7d3b56b924a` |

4. Seguire la sezione 11 del piano dalla root del laboratorio. Per i comandi Bash su Windows usare Git Bash. Arrestarsi a ogni errore. Verificare che gate sia pronto prima di eseguire il replay. Non riutilizzare la traccia di riferimento al posto dell'output generato.
5. Attesi 590 elementi e 151 casi con 151 controlli di processo. Dopo il check leggere lo stato e registrare sia il verdetto sia eventuali avvisi. Gli ID e le decisioni devono corrispondere. La latenza dipende dalla macchina. Z3 mancante in osservazione non equivale a una verifica formale superata.

Il file `SHA256SUMS.txt` nel pacchetto consente di controllare l'integrità dei file distribuiti. Le ricevute di esecuzione devono essere prodotte localmente.
