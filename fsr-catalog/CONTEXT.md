---
scope: cards of the resources FSR knows, by domain, technology and activity
---

# Catalogo FSR

Percorso: `dominio/tecnologia/attivita/tipo/nome.tipo.md`. Domini: `software`, `data` (i database),
`agents`, `business`, `content`, `design`, `devops`, `finance`, `healthcare`, `operations`,
`research`, `security`. Il dominio ordina le cartelle e non e' un indizio per la selezione.

Tecnologia `general` quando la risorsa non ne nomina una del vocabolario condiviso; attivita'
`general` quando non ne serve una sola. Una scheda senza tecnologia conta solo se la richiesta
contiene un suo alias proprio, e la tecnologia citata nella richiesta non la esclude. Schema: `schemas/directory-catalog-v1.schema.json`. Lingue degli alias: `it`, `en`.

Fonti ammesse: skill, agent e comandi installati, citati per origine, tipo e nome. Le definizioni non
si copiano qui. Conflitti (tipo, percorso, sorgente mancante o doppia): la scheda resta fuori
dall'indice con una diagnosi, finche' non viene corretta. Le schede con `proposed: true` sono
proposte da rivedere.

Le schede generate in blocco (classificazione e alias prodotti da un modello) non sono state riviste
da una persona, anche se non portano `proposed: true`: un percorso o un alias puo' essere sbagliato.

Questa prosa e' per le persone: il compilatore legge solo il front matter.
