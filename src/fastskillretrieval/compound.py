"""Optional bilingual retrieval for explicit requests involving two capability kinds."""

import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from . import index_generations

FILLER = set(
    "agent agents skill skills command commands tool tools patterns guide best practices src"
    .split()
)
TECH = (
    (
        "SQL PostgreSQL MySQL SQLite Oracle Redis Supabase Prisma Django "
        "Celery Flask FastAPI Python pytest "
        "Java Kotlin Spring Maven Gradle JDK Go Golang Rust Cargo "
        "TypeScript JavaScript Node Bun React Angular "
        "Vue Next Vercel Cloudflare Wrangler Docker Kubernetes Helm Git GitHub "
        "Playwright Cypress Jest "
        "Vitest GraphQL REST Terraform AWS Azure GCP MCP OAuth OIDC JWT ARIA WCAG Bash PowerShell"
    )
    .lower()
    .split()
)
ENG_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
PURPOSE = re.compile(
    r"\b(?:use(?: this)? (?:when|for)|triggers? when|applies? when|best for)\b", re.I
)
HEADINGS = re.compile(r"^#{2,4}\s+(.*)$", re.M)
BODY_STOP = re.compile(
    r"prompt defense|disclaimer|instructions|prompt injection|security baseline", re.I
)


def words(text):
    return ENG_TOKEN.findall(text.lower())


def name_words(name):
    return [
        w for w in words(re.sub(r"^(?:agent|cmd)--", "", name).split("--")[0]) if w not in FILLER
    ]


def build_fields(record):
    raw = re.sub(r"\s+", " ", record["raw"]).strip()
    found = PURPOSE.search(raw)
    desc = raw[: found.start()].strip() if found and found.start() >= 25 else raw
    when = raw[found.end() :].strip() if found and found.start() >= 25 else ""
    title = " ".join(name_words(record["name"]))
    headings = [
        h for h in HEADINGS.findall(record["body"]) if len(h) <= 95 and not BODY_STOP.search(h)
    ]
    task_words = set(words(title + " " + desc))
    tech = " ".join(word for word in TECH if word in task_words)
    context = " ".join(headings[:6])
    return title, desc[:500], when[:400], tech, context[:320]


class Model:
    def __init__(self, path):
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.tokenizer.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(path / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.inputs = {i.name for i in self.session.get_inputs()}

    def run(self, texts, *, embed=False):
        for start in range(0, len(texts), 16):
            batch = self.tokenizer.encode_batch(list(texts[start : start + 16]))
            inputs = {
                "input_ids": np.array([x.ids for x in batch], dtype=np.int64),
                "attention_mask": np.array([x.attention_mask for x in batch], dtype=np.int64),
                "token_type_ids": np.array([x.type_ids for x in batch], dtype=np.int64),
            }
            scores = self.session.run(None, {k: v for k, v in inputs.items() if k in self.inputs})[
                0
            ]
            if embed:
                mask = inputs["attention_mask"][..., None]
                pooled = (scores * mask).sum(axis=1) / mask.sum(axis=1)
                scores = pooled / np.linalg.norm(pooled, axis=-1, keepdims=True)
            yield scores

    def embed(self, texts):
        return np.concatenate(list(self.run(texts, embed=True)))


ACTIONS = {
    "review": "review reviewer revisione revisionare rivedi revisiona inspect",
    "build": "build compilation compile compilazione compilare linker resolver",
    "test": "test testing tests copertura coverage collaudo pytest",
    "cache": "cache caching eviction ttl scadenze expiration",
    "migration": "migration migrations migrazione migrazioni backfill rollback",
    "deploy": "deploy deployment distribuire rilascio pubblicare",
}
ALIASES = {"c++": "cpp", "c#": "csharp", "golang": "go", "postgres": "postgresql"}
TECH_SET = set(TECH) | {"flutter", "swift", "cpp", "csharp", "dart", "celery"}


def tags(text):
    tokens = {ALIASES.get(w, w) for w in re.findall(r"c\+\+|c#|[a-z0-9]+", text.lower())}
    return tokens & TECH_SET, {
        k for k, labels in ACTIONS.items() if tokens.intersection(labels.split())
    }


def fingerprint(directory):
    files = [directory / "registry.sqlite3", directory / "sources.json"]
    distilled = directory / "distilled-cues.json"
    if distilled.exists():
        files.append(distilled)
    return [
        (p.stat().st_size, p.stat().st_mtime_ns) for p in files
    ]


def build(directory, model_path):
    signature = fingerprint(directory)
    source = json.loads((directory / "sources.json").read_text(encoding="utf-8"))
    cue_path = directory / "distilled-cues.json"
    cues = json.loads(cue_path.read_text(encoding="utf-8")) if cue_path.is_file() else {}
    native = sqlite3.connect(
        (directory / "registry.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    )
    records = []
    for name, manifest, aliases in native.execute(
        "SELECT c.name,c.manifest,f.aliases FROM capabilities c JOIN capability_fts f "
        "ON f.capability_id=c.id WHERE c.status='enabled' ORDER BY c.name"
    ):
        meta = json.loads(manifest)
        fields = build_fields(
            dict(name=name, raw=meta["description_original"], body=meta["definition"]["body"])
        )
        kind = source[name]["kind"]
        title, description, intent, tech, sections = fields
        card = cues.get(name, {}) if kind in {"skill", "agent"} else {}
        if card.get("use_when"):
            intent = " ".join(filter(None, (intent, card["use_when"])))
        # The lexical builder has already appended the card keywords to f.aliases.
        records.append((name, kind, title, description, intent, tech, sections, aliases))
    native.close()
    if not records:
        raise ValueError("Empty catalog")
    texts = []
    for name, kind, title, description, intent, tech, sections, _ in records:
        card = cues.get(name, {}) if kind in {"skill", "agent"} else {}
        keywords = f" Keywords: {card['keywords']}." if card.get("keywords") else ""
        texts.append(
            f"passage: {title}. Function: {description}. When to use: {intent}."
            f"{keywords} Technologies: {tech}. Topics: {sections}"
        )
    vectors = Model(model_path).embed(texts).astype("float32")
    fd, tmp = tempfile.mkstemp(dir=directory)
    os.close(fd)
    try:
        db = sqlite3.connect(tmp)
        try:
            db.execute(
                "CREATE VIRTUAL TABLE idx USING fts5(name UNINDEXED, kind UNINDEXED, "
                "title, purpose, intent, tech, sections, aliases, tokenize='porter unicode61')"
            )
            db.executemany("INSERT INTO idx VALUES (?,?,?,?,?,?,?,?)", records)
            db.execute("CREATE TABLE cards(name PRIMARY KEY, kind, tech, actions, vector BLOB)")
            for (name, kind, title, desc, *_), vec in zip(records, vectors, strict=True):
                tech, actions = tags(title)
                more_tech, more_actions = tags(desc)
                db.execute(
                    "INSERT INTO cards VALUES (?,?,?,?,?)",
                    (
                        name,
                        kind,
                        " ".join(sorted(tech or more_tech)),
                        " ".join(sorted(actions or more_actions)),
                        vec.tobytes(),
                    ),
                )
            db.execute("CREATE TABLE metadata(signature, model)")
            db.execute(
                "INSERT INTO metadata VALUES (?,?)",
                (json.dumps(signature), str(model_path.resolve())),
            )
            db.commit()
        finally:
            db.close()
        if signature != fingerprint(directory):
            raise ValueError("Index changed during build")
        os.replace(tmp, directory / "compound.sqlite3")
    finally:
        Path(tmp).unlink(missing_ok=True)


def build_published(directory, model_path):
    """``build`` for the base index too: readers follow the generation pointer, not <home>/index."""
    directory = directory.resolve()
    home, agent = directory.parent.parent, directory.name
    if directory.parent.name != "index" or not index_generations.active(home, agent):
        build(directory, model_path)
        return
    with index_generations.writer_lock(home, agent):
        generation = index_generations.active(home, agent)
        if not index_generations.mirrored(home, agent, generation.name):
            error = index_generations.mirror(home, agent, generation)
            if error:
                raise OSError(error["mirror_error"])
        source = generation / "index" / agent
        build(source, model_path)
        shutil.copy2(source / "compound.sqlite3", directory / "compound.sqlite3")


class Router:
    def __init__(self, directory):
        self.db = sqlite3.connect(
            (directory / "compound.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
        )
        signature, path = self.db.execute("SELECT signature,model FROM metadata").fetchone()
        if signature != json.dumps(fingerprint(directory)):
            raise ValueError("Rebuild compound index")
        self.model = Model(Path(path))
        self.cards = {}
        vectors = []
        for n, k, t, a, v in self.db.execute("SELECT * FROM cards ORDER BY name"):
            self.cards[n] = (k, set(t.split()), set(a.split()))
            vectors.append(np.frombuffer(v, dtype="float32"))
        self.names = list(self.cards)
        self.vectors = np.stack(vectors)

    def _scores(self, clauses):
        vectors = self.model.embed(["query: " + c["query"] for c in clauses])
        for c, vec in zip(clauses, vectors, strict=True):
            yield c, self.vectors @ vec

    def _rank(self, clause, scores, allowed=None):
        scoped = allowed is not None
        excluded = set(clause.get("exclude", ()))  # resources of another project
        if scoped:
            allowed = allowed - excluded
        extra = clause["coding_scope"]["terms"] if scoped else []
        terms = [term for term in [*clause["terms"], *extra] if term not in FILLER]
        match = " OR ".join('"' + term.replace('"', '""') + '"' for term in dict.fromkeys(terms))
        restriction = " AND name NOT IN (SELECT value FROM json_each(?))"
        params = [match, clause["kind"], json.dumps(sorted(excluded))]
        if scoped:
            restriction += " AND name IN (SELECT value FROM json_each(?))"
            params.append(json.dumps(sorted(allowed)))
        lex = list(self.db.execute(
            "SELECT name,-bm25(idx,0,0,8,4,4,7,1,2) AS s FROM idx "
            f"WHERE idx MATCH ? AND kind=?{restriction} ORDER BY s DESC,name LIMIT 35", params,
        )) if match else []
        return clause, lex, self._dense(clause["kind"], scores, allowed, excluded)

    def _dense(self, kind, scores, allowed, excluded):
        """The closest names by embedding: within ``allowed`` when given, else of ``kind``."""
        if allowed is not None:
            indices = [i for i, name in enumerate(self.names) if name in allowed]
            ordered = np.argsort(-scores[indices], kind="stable")[:35]
            return [self.names[indices[i]] for i in ordered]
        order = np.argsort(-scores, kind="stable")
        return [
            self.names[i]
            for i in [i for i in order if self.names[i] not in excluded][:35]
            if self.cards[self.names[i]][0] == kind
        ]

    def ranks(self, clauses):
        for clause, scores in self._scores(clauses):
            yield self._rank(clause, scores)

    def select(self, clauses, policy):
        for clause, scores in self._scores(clauses):
            scope = clause.get("coding_scope")
            allowed = {
                name for name in scope["names"]
                if name in self.cards and self.cards[name][0] == clause["kind"]
            } if scope else set()
            if allowed:
                name = self.choose(self._rank(clause, scores, allowed), policy)
                if name is not None:
                    yield name, True
                    continue
            yield self.choose(self._rank(clause, scores), policy), False

    def choose(self, ranked, policy):
        c, lex, dense = ranked
        tech, actions = tags(c["query"])
        names = [n for n, _ in lex]
        if policy in ("taxonomy", "both") and tech and actions:
            options = [
                n
                for n in self.names
                if self.cards[n][0] == c["kind"]
                and tech & self.cards[n][1]
                and actions & self.cards[n][2]
            ]
            options = [n for n in options if n in names[:20] or n in dense[:8]]
            if options:
                return max(
                    options,
                    key=lambda n: (
                        (1 / (2 + names.index(n)) if n in names else 0)
                        + (1 / (2 + dense.index(n)) if n in dense else 0)
                    ),
                )
        if policy in ("technology", "both"):
            shared = [n for n in names[:10] if n in dense[:8] and tech & tags(n)[0]]
            if shared:
                return min(shared, key=lambda n: names.index(n) + dense.index(n))
        eligible = [n for n, s in lex[:5] if s >= 12]
        shared = [n for n in eligible if n in dense[:3]]
        if shared:
            return min(shared, key=lambda n: eligible.index(n) + dense.index(n))
        return next(iter(eligible), None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("build", "query"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument(
        "--policy", choices=("strict", "technology", "taxonomy", "both"), default="both"
    )
    args = parser.parse_args()
    if args.operation == "build":
        if args.model is None:
            parser.error("--model is required to build the index")
        build_published(args.directory, args.model)
    else:
        router = Router(args.directory)
        clauses = json.load(sys.stdin)
        selected = list(router.select(clauses, args.policy))
        names = [name for name, _ in selected]
        if any("coding_scope" in clause for clause in clauses):
            print(json.dumps({"names": names, "scoped": [used for _, used in selected]}))
        else:
            print(json.dumps(names))


if __name__ == "__main__":
    main()
