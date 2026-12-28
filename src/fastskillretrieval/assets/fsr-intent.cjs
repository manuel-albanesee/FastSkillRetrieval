'use strict';

// Stage B from the paired abstention experiment. Only suppress a prompt when
// every clause is clearly non-operative. The classifier handles the other cases.
const OPERATIONS = 'review|inspect|revisiona(?:re)?|rivedi|rivedere|analizza(?:re)?|build|compile|compila(?:re)?'
  + '|test|verify|check|testa(?:re)?|verifica(?:re)?|controlla(?:re)?|collauda(?:re)?'
  + '|deploy|release|publish|pubblica(?:re)?|distribui(?:sci|re)|rilascia(?:re)?|migrate|backfill|migra(?:re)?'
  + '|cache|diagnose|troubleshoot|debug|diagnostica(?:re)?|indaga(?:re)?'
  + '|fix|edit|modify|change|corregg(?:i|ere)|modifica(?:re)?|cambia(?:re)?|sistema(?:re)?'
  + '|explain|spiega(?:re)?|configure|set up|configura(?:re)?|imposta(?:re)?';
const REQUESTS = 'usa(?:re)?|use|invoca(?:re)?|invoke|lancia(?:re)?|avvia(?:re)?|start|run|esegui(?:re)?|execute'
  + '|carica(?:re)?|load|trova(?:re)?|find|cerca(?:re)?|suggerisci|indicami|suggest|chiedi|ask|delega(?:re)?'
  + '|delegate|affida(?:re)?|crea(?:re)?|create|prepara(?:re)?|prepare|scrivi|write|aggiungi|add|rimuovi'
  + '|remove|implementa(?:re)?|implement';
const TEXT_OP = 'traduci|translate|trascrivi|transcribe|riscrivi|rewrite|copy|copia(?:mi)?|repeat|ripeti|cita'
  + '|quote|riporta|conta|count|spell|riassumi|summari[sz]e|estrai|extract|rispondi|reply|formatta|format'
  + '|parafrasa|paraphrase';
const POLITE = String.raw`(?:(?:per favore|please)[, ]+)?(?:(?:puoi|potresti|mi puoi|mi potresti|could you|can you|would you)\s+)?`;
const NEGATE = "non|evita(?: di)?|senza|do not|don['’]t|never|avoid|without";
const HEADS = `${OPERATIONS}|${REQUESTS}|${TEXT_OP}`;
const NEXT_HEAD = String.raw`(?=${POLITE}(?:(?:${NEGATE})\s+)?(?:${HEADS})\b)`;
// The lookahead is written once: repeating it per branch doubles the time needed to compile the pattern.
const CLAUSE = new RegExp(String.raw`[.!?;]\s+|\n+|(?:,?\s+(?:e poi|poi|and then|then|ma|but|e|and)\s+|,\s+)${NEXT_HEAD}`, 'u');
const NEGATED_HEAD = new RegExp(String.raw`^${POLITE}(?:${NEGATE})\s+(?:fare\s+)?(?:${HEADS})\b`, 'u');
const TEXT_HEAD = new RegExp(String.raw`^${POLITE}(?:${TEXT_OP})\b`, 'u');
const QUOTED = /```[\s\S]*?```|`[^`\n]*`|«[^»]*»|“[^”]*”|"[^"\n]*"|(?<![\p{L}\p{N}_])'[^'\n]+'(?![\p{L}\p{N}_])/gu;
const REPORT_HEADS = 'il log|the log|il messaggio|the message|il testo|the text';
const REPORT = new RegExp(String.raw`^(?:${REPORT_HEADS})\b.*\b(?:dice|riporta|says|contains)\b.*\bliteralfragment\b`, 'u');
const META_HEADS = 'come si (?:scrive|traduce|pronuncia)|quante lettere|quanti caratteri|how (?:many|long)';
const META = new RegExp(String.raw`^(?:${META_HEADS}|what does .+ (?:mean|stand for)|was .+ (?:a phrase|one of the words))\b`, 'u');
const TEXT_OBJECT = /\b(?:literalfragment|diagnosticfragment|parol[ae]|word|frase|sentence|heading|title|titolo|letter[ae]|characters?|riga|line|sillab[ae]|syllables?|testo|string[ae]?|paragraph|paragrafo|message|messaggio|etichetta|label|virgola|comma|quote|virgolette|pronuncia|verbatim|letteralmente)\b/u;
const NO_OP_WORDS = "ok(?:ay)?|grazie(?: mille)?|thanks|thank you|perfetto|bene|è tutto|that['’]s all|fine|scusa|understood|capito";
const NO_OP = new RegExp(`^(?:${NO_OP_WORDS})$`, 'u');
// How a first clause that can be non operative begins. A prompt that begins otherwise is operative, and the
// long patterns above need not be compiled for it.
const OPENINGS = new RegExp(String.raw`^(?:${POLITE}(?:${NEGATE}|${TEXT_OP})|${REPORT_HEADS}|${META_HEADS}`
  + `|what does |was |${NO_OP_WORDS})`, 'u');

// The clauses of a masked prompt that may be non operative; none when its opening already rules that out.
function doubtfulClauses(masked) {
  // Unless punctuation opens the prompt, its first clause starts where the prompt starts.
  if (!/^[,.!?;]/.test(masked) && !OPENINGS.test(masked)) return [];
  return masked.split(CLAUSE).map(text => text.replace(/^[ ,.!?;\t]+|[ ,.!?;\t]+$/g, '')).filter(Boolean);
}

function clearlyNonOperative(prompt) {
  const masked = prompt.normalize('NFKC').replace(QUOTED, text => (
    /\b(?:error|errors|errore|errori|exception|failed|failure|panic)\b/iu.test(text)
      ? ' diagnosticfragment ' : ' literalfragment '
  )).toLowerCase().trim();
  const clauses = doubtfulClauses(masked);
  return clauses.length > 0 && clauses.every(text => {
    if (NO_OP.test(text)) return true;
    if (NEGATED_HEAD.test(text) && !/^non (?:funziona|compila|parte|si avvia|riesco)\b/u.test(text)) {
      return !/\b(?:unless|if|until|se|a meno che|finché)\b/u.test(text);
    }
    if (REPORT.test(text) && !/\b(?:error|errore|failed|fallit[oa])\b/u.test(text)) return true;
    return (TEXT_HEAD.test(text) || META.test(text)) && TEXT_OBJECT.test(text);
  });
}

function weightedDot(terms, vocabulary) {
  const counts = new Map();
  for (const term of terms) {
    if (Object.hasOwn(vocabulary, term)) counts.set(term, (counts.get(term) ?? 0) + 1);
  }
  let squaredNorm = 0;
  let dot = 0;
  for (const [term, count] of counts) {
    const [idf, coefficient] = vocabulary[term];
    const value = count * idf;
    squaredNorm += value * value;
    dot += value * coefficient;
  }
  return squaredNorm ? dot / Math.sqrt(squaredNorm) : 0;
}

function* wordFeatures(text) {
  const words = text.match(/[\p{L}\p{N}_]{2,}/gu) || [];
  for (const [i, word] of words.entries()) {
    yield word;
    if (i + 1 < words.length) yield word + ' ' + words[i + 1];
  }
}

function* characterFeatures(text) {
  for (const word of text.split(/\s+/u).filter(Boolean)) {
    const padded = Array.from(' ' + word + ' ');
    for (let size = 3; size <= 5; size++) {
      if (padded.length <= size) {
        yield padded.join('');
        break;
      }
      for (let i = 0; i + size <= padded.length; i++) yield padded.slice(i, i + size).join('');
    }
  }
}

function probability(prompt, model) {
  const text = prompt.toLowerCase().normalize('NFKD').replace(/\p{M}/gu, '');
  const odds = model.intercept + weightedDot(wordFeatures(text), model.word)
    + weightedDot(characterFeatures(text), model.char);
  return 1 / (1 + Math.exp(-odds));
}

function evaluate(prompt) {
  const model = require('./fsr-intent-model.json');
  if (model.version !== 1 || !Number.isFinite(model.threshold)) throw Error('Unsupported intent model');
  const version = `v${model.version}-${model.training_sha256.slice(0, 12)}`;
  if (clearlyNonOperative(prompt)) {
    return {decision: 'suppress', reason: 'text_only', version, score: null, threshold: model.threshold};
  }
  const score = probability(prompt, model);
  if (!Number.isFinite(score)) throw Error('Invalid intent score');
  // Calibration uses the next representable float above a suppressed score.
  // Keep the boundary conservative across JS/Python summation differences.
  const decision = score >= model.threshold + 1e-12 ? 'pass' : 'suppress';
  return {decision, reason: 'classifier', version, score, threshold: model.threshold};
}

module.exports = {evaluate, probability, clearlyNonOperative};
