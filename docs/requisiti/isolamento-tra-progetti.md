---
id: req-20261228-isolamento-tra-progetti
type: Requirement
description: Con un FSR_HOME condiviso, le risorse visibili solo a un progetto non compaiono nei prompt che arrivano da fuori quel progetto
status: attivo
revision: 1
validFrom: 2026-12-28
validTo:
supersedes:
sourceRef: docs/icm/release/accettazione.md
---

## Criteri
- AC-01: init-index marca ciò che è raccolto solo grazie al progetto (risorse, plugin locali o abilitati solo lì) e registra il percorso reale del progetto in fsr_project_scope.
- AC-02: Fuori dal progetto nomi, descrizioni e testi marcati non compaiono in nessuna uscita dell'hook, per Claude e Codex, in ogni modo (tipo, clausole, catalogo, tassonomia, suggest, banner).
- AC-03: L'esclusione precede i limiti di ranking: le risorse marcate non tolgono posti a quelle lecite, anche sul percorso composto facoltativo e nella diagnostica.
- AC-04: Nel progetto, in una sua sottocartella o via link simbolico le risorse marcate restano disponibili.
- AC-05: cwd assente, relativa, non leggibile o con solo un prefisso in comune vale come fuori. Su Windows il confronto ignora maiuscole e tipo di separatore.
- AC-06: Cattura, forecast e distillazione del learning avviati fuori dal progetto non contengono risorse marcate.
- AC-07: La firma dell'indice include versione dello scope, radice e risorse marcate, così --if-stale ricostruisce anche per una copia del progetto altrove.
- AC-08: Un indice senza fsr_project_scope si legge come prima finché non viene ricostruito.
- AC-09: init-index in B sostituisce l'indice: le risorse di B compaiono solo da quel momento e quelle di A spariscono.

## Accettazioni
