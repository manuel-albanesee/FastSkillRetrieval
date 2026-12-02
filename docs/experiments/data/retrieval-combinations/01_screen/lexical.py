"""Rebuild experimental lexical indexes from the same immutable published catalog."""
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from time import perf_counter

from snowballstemmer import stemmer

ROOT = Path(__file__).resolve().parent.parent
SQLITE = Path(os.environ.get("FSR_COMBINATIONS_DB",
    ".icm/retrieval-it/00_baseline/fsr-extended/index/claude/registry.sqlite3")).resolve()
COLS = ("description", "capabilities", "use_when", "aliases", "technologies")
STOP = set("a an the for on to from of in and is by use with or as when how you your using".split())
FILLER = set("agent agents skill skills command commands tool tools patterns guide best practices src".split())
stems = stemmer("italian")
EN_IT = {
    "review": "revisione rivedere controllo",
    "testing": "collaudo prove test",
    "debugging": "diagnosi diagnostica analisi",
    "build": "compilazione compilare",
    "migration": "migrazione migrazioni",
    "database": "banca dati tabelle",
    "deployment": "rilascio pubblicazione",
    "scheduling": "schedulazione pianificazione oraria",
    "authorization": "autorizzazione permessi",
    "accessibility": "accessibilità tastiera",
    "architecture": "architettura progettazione",
    "documentation": "documentazione guida",
    "dependency": "dipendenze dipendenza",
    "performance": "prestazioni latenza",
    "optimization": "ottimizzazione ottimizzare",
    "monitoring": "monitoraggio sorveglianza",
    "refactoring": "ristrutturazione riordino",
    "onboarding": "orientamento introduzione",
    "rendering": "visualizzazione ridisegno",
    "pagination": "paginazione pagine",
    "error": "errore guasto",
    "queue": "coda code",
    "security": "sicurezza protezione",
    "retry": "ritentare tentativi",
    "coverage": "copertura",
    "parallel": "parallelo concorrenza",
    "logs": "log registri",
    "index": "indice indici",
    "rollback": "ripristino annullamento",
}
TECH = (
    "SQL PostgreSQL MySQL SQLite Oracle Redis Supabase Prisma Django Celery Flask FastAPI Python pytest "
    "Java Kotlin Spring Maven Gradle JDK Go Golang Rust Cargo TypeScript JavaScript Node Bun React Angular "
    "Vue Next Vercel Cloudflare Wrangler Docker Kubernetes Helm Git GitHub Playwright Cypress Jest "
    "Vitest GraphQL REST Terraform AWS Azure GCP MCP OAuth OIDC JWT ARIA WCAG Bash PowerShell"
).lower().split()
ENG_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
PURPOSE = re.compile(r"\b(?:use(?: this)? (?:when|for)|triggers? when|applies? when|best for)\b", re.I)
HEADINGS = re.compile(r"^#{2,4}\s+(.*)$", re.M)
BODY_STOP = re.compile(r"prompt defense|disclaimer|instructions|prompt injection|security baseline", re.I)


def words(text):
    return ENG_TOKEN.findall(text.lower())


def unique(items):
    return list(dict.fromkeys(items))


def name_words(name):
    return [w for w in words(re.sub(r"^(?:agent|cmd)--", "", name).split("--")[0]) if w not in FILLER]


def catalog():
    db = sqlite3.connect(SQLITE.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    sources = json.loads(SQLITE.with_name("sources.json").read_text(encoding="utf-8"))
    select = ", ".join("f." + c for c in COLS)
    for row in db.execute(f"SELECT c.name,c.manifest,{select} FROM capabilities c "
                          "JOIN capability_fts f ON f.capability_id=c.id WHERE c.status='enabled'"):
        record = dict(row)
        # The registry stages every definition as a skill; sources.json is the native kind.
        record["kind"] = sources[record["name"]]["kind"]
        meta = json.loads(record.pop("manifest"))
        record["raw"] = meta["description_original"]
        record["body"] = meta["definition"]["body"]
        yield record
    db.close()


def build_fields(record):
    raw = re.sub(r"\s+", " ", record["raw"]).strip()
    found = PURPOSE.search(raw)
    desc = raw[:found.start()].strip() if found and found.start() >= 25 else raw
    when = raw[found.end():].strip() if found and found.start() >= 25 else ""
    title = " ".join(name_words(record["name"]))
    headings = [h for h in HEADINGS.findall(record["body"]) if len(h) <= 95 and not BODY_STOP.search(h)]
    task_words = set(words(title + " " + desc))
    tech = " ".join(word for word in TECH if word in task_words)
    context = " ".join(headings[:6])
    keywords = set(words(title + " " + desc + " " + when)) - STOP
    bilingual = " ".join(ita for en, ita in EN_IT.items() if en in keywords)
    return title, desc[:500], when[:400], tech, context[:320], bilingual


class Index:
    def __init__(self, records, mode, tokenizer="porter unicode61"):
        self.db = sqlite3.connect(":memory:")
        self.mode = mode
        assert tokenizer in ("porter unicode61", "unicode61", "trigram")
        if mode == "base":
            cols = ["name UNINDEXED", "kind UNINDEXED", *COLS]
            rows = [(r["name"], r["kind"], *(r[c] for c in COLS)) for r in records]
            self.weights = "0,0,5,4,4,3,2"
        else:
            cols = ["name UNINDEXED", "kind UNINDEXED", "title", "purpose", "when_to_use", "tech", "sections", "aliases"]
            rows = []
            for r in records:
                title, desc, when, tech, context, bilingual = build_fields(r)
                aliases = ((r["aliases"] + " " + bilingual) if mode in ("bilingual", "italian-stem")
                           else r["aliases"])
                if mode == "title-typos":
                    desc, when, context, aliases = "", "", "", ""
                if mode == "no-sections":
                    context = ""
                fields = [title, desc, when, tech, context, aliases]
                if mode == "italian-stem":
                    fields = [" ".join(stems.stemWords(words(value))) for value in fields]
                rows.append((r["name"], r["kind"], *fields))
            self.weights = "0,0,8,4,4,7,1,2"
        self.db.execute(f"CREATE VIRTUAL TABLE idx USING fts5({','.join(cols)}, tokenize='{tokenizer}')")
        self.db.executemany(f"INSERT INTO idx VALUES ({','.join('?' for _ in cols)})", rows)
        self.sql = f"SELECT name, -bm25(idx,{self.weights}) AS score FROM idx WHERE idx MATCH ? ORDER BY score DESC, name LIMIT ?"

    def search(self, terms, cap=35, restrict_kind=None):
        if self.mode == "title-typos":
            terms = [t for t in terms if len(t) >= 5]
        if self.mode == "italian-stem":
            terms = stems.stemWords(terms)
        if not terms:
            return []
        sql = self.sql if not restrict_kind else self.sql.replace("ORDER BY", "AND kind = ? ORDER BY")
        pattern = " OR ".join('"' + t.replace('"', '""') + '"' for t in unique(terms))
        args = [pattern, restrict_kind, cap] if restrict_kind else [pattern, cap]
        return [(name, round(score, 6)) for name, score in self.db.execute(sql, args)]


def rrf(*rankings, weights=None, k=20):
    accum = {}
    for rank, weight in zip(rankings, weights or [1] * len(rankings)):
        for i, (name, _) in enumerate(rank, 1):
            accum[name] = accum.get(name, 0) + weight / (k+i)
    return sorted(accum.items(), key=lambda pair: (-pair[1], pair[0]))


def interleave(*rankings):
    taken = set()
    output = []
    for i in range(max(map(len, rankings), default=0)):
        for rank in rankings:
            if i < len(rank) and rank[i][0] not in taken:
                output.append(rank[i])
                taken.add(rank[i][0])
    return output


def route(prompt):
    match = re.search(r"(?:^|\W)(?:subagents?|subagent[ei]|deleg\w+|affid\w+|agente specializz\w+)(?:\W|$)", prompt, re.I)
    command = re.search(r"\b(?:comando|command)\b", prompt, re.I)
    skill = re.search(r"\bskill\b", prompt, re.I)
    if match and skill:
        return None
    if match:
        return "agent"
    if command:
        return "command"
    if skill:
        return "skill"
    return None


def variants(indexes, row):
    original = row["terms"]
    expanded = unique(original + [en for _, alternatives in row["options"] for en in alternatives])
    translation = row["translation"]
    reduced = [term for term in expanded if term not in FILLER]
    original_idx = indexes["base"]
    structured_idx = indexes["fields"]
    base = original_idx.search(expanded)
    fields = structured_idx.search(reduced)
    bi = indexes["bilingual"].search(reduced)
    translated = original_idx.search(translation)
    lexical = {
        "orig": original_idx.search(original),
        "bm25": base,
        "translated": translated,
        "concat": original_idx.search(unique(expanded + translation)),
        "split-translation": rrf(base, translated, weights=[1, 0.7]),
        "split-translation-quota": interleave(base, translated),
        "fields": fields,
        "fields-no-sections": indexes["no-sections"].search(reduced),
        "fields-bilingual": bi,
        "fields-unicode": indexes["unicode"].search(reduced),
        "fields-it-stem": indexes["italian-stem"].search(reduced),
        "fields-trigram": rrf(fields, indexes["title-typos"].search(original), weights=[1, 0.3]),
        "dual-fields": rrf(base, fields),
        "dual-bilingual": rrf(base, bi),
        "dual-bilingual-translation": rrf(base, bi, translated, weights=[1, 1, 0.5]),
    }
    kind = route(row["prompt"])
    by_type = structured_idx.search(reduced, restrict_kind=kind) if kind else fields
    lexical["fields-typed"] = by_type
    lexical["typed-mix"] = interleave(by_type, bi) if kind else rrf(fields, bi)
    return {key: result[:35] for key, result in lexical.items()}


def run(confirm):
    case_file = "02_confirm/cases-prepared.json" if confirm else "00_inputs/cases.json"
    data = json.loads((ROOT/case_file).read_text())
    records = list(catalog())
    indexes = {x: Index(records, x) for x in ("base", "fields", "no-sections", "bilingual", "italian-stem")}
    indexes["unicode"] = Index(records, "fields", "unicode61")
    indexes["title-typos"] = Index(records, "title-typos", "trigram")
    for rows in data.values():
        for row in rows:
            start = perf_counter()
            row["ranks"] = variants(indexes, row)
            row["matrixMs"] = (perf_counter()-start)*1000
    out = ROOT/("02_confirm/lexical.json" if confirm else "01_screen/lexical.json")
    out.write_text(json.dumps(data, ensure_ascii=False)+"\n")
    print(f"{len(records)} capabilities, {sum(map(len,data.values()))} queries, {len(next(iter(data.values()))[0]['ranks'])} lexical pools")


if __name__ == "__main__":
    run("--confirm" in sys.argv)
