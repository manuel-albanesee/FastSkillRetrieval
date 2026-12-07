import json
import shutil
import sqlite3

import pytest
from test_prompt_hook import _registry, _run

from fastskillretrieval.coding_taxonomy import index_facets

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required for the hook"
)


@pytest.fixture
def catalog(tmp_path):
    entries = {
        "agent--kotlin-build-resolver": ("agent", "Repairs Gradle builds and compiler errors."),
        "agent--kotlin-reviewer": ("agent", "Reviews Kotlin diffs. Gradle is managed elsewhere."),
        "typescript-test": ("skill", "Writes TypeScript unit tests."),
        "typescript-review": ("skill", "Reviews TypeScript diffs."),
        "agent--rust-reviewer": ("agent", "Reviews ownership and borrowing in Rust code."),
        "generalist": ("skill", "Discuss a task without a stated scope."),
    }
    _registry(tmp_path, {name: kind for name, (kind, _) in entries.items()})
    directory = tmp_path / "index" / "claude"
    registry = directory / "registry.sqlite3"
    sources = json.loads((directory / "sources.json").read_text(encoding="utf-8"))
    with sqlite3.connect(registry) as db:
        db.execute("ALTER TABLE capabilities ADD COLUMN manifest TEXT")
        # Give all entries comparable lexical scores to isolate the SQL restriction.
        terms = "kotlin gradle build typescript test review rust ownership redis cache regression"
        for name, (_, description) in entries.items():
            db.execute(
                "UPDATE capability_fts SET description=? WHERE capability_id=?", (terms, name)
            )
            db.execute(
                "UPDATE capabilities SET manifest=? WHERE name=?",
                (json.dumps({"description_original": description}), name),
            )
        index_facets(db, sources)
    return tmp_path, registry


def dossier(home, prompt, mode):
    _run(home, {"prompt": prompt, "session_id": mode}, FSR_CODING_TAXONOMY=mode)
    with sqlite3.connect(home / "learning" / "reviews.sqlite3") as db:
        (raw,) = db.execute("SELECT dossier FROM cases WHERE session=?", (mode,)).fetchone()
        return json.loads(raw)


@pytest.mark.parametrize("mode", ["1", "all"])
def test_scopes_bm25_by_activity_technology_and_kind(catalog, mode):
    home, registry = catalog
    prompt = "Delega a un subagent la correzione della build Kotlin su Gradle"
    control, scoped = (dossier(home, prompt, setting) for setting in ("0", mode))
    assert len(control["candidates"]) > 1 and "coding_taxonomy" not in control
    assert [candidate["id"] for candidate in scoped["candidates"]] == [
        "agent--kotlin-build-resolver",
    ]
    assert scoped["coding_taxonomy"]["clauses"] == [
        {"technology": ["kotlin", "gradle"], "activity": "build", "kind": "agent", "eligible": 1}
    ]
    with sqlite3.connect(registry) as db:
        assert db.execute("SELECT * FROM fsr_coding_facets WHERE name='agent--kotlin-reviewer' "
                          "AND concept='gradle'").fetchone() is None


def test_uses_aliases_and_keeps_each_supported_clause(catalog):
    home, _ = catalog
    scoped = dossier(
        home, "Usa una skill per i test TS di regression e chiedi un subagent "
        "per la review rustlang sull'ownership", "1"
    )
    assert scoped["coding_taxonomy"]["status"] == "applied"
    assert [candidate["id"] for candidate in scoped["candidates"]][:2] == [
        "typescript-test", "agent--rust-reviewer",
    ]


@pytest.mark.parametrize("prompt,reason", [
    ("Sistemami la build", "ambiguous_or_unscoped"),
    ("Usa una skill per i test TS e chiedi una skill per la cache Redis", "no_ranked_match"),
    ("Traduci la frase «review rustlang»", "ambiguous_or_unscoped"),
])
def test_falls_back_to_full_request(catalog, prompt, reason):
    home, _ = catalog
    control, scoped = (dossier(home, prompt, mode) for mode in ("0", "1"))
    assert scoped.pop("coding_taxonomy")["reason"] == reason
    for key in ("shown_candidates", "injected_context", "delivery", "intent_filter"):
        assert scoped[key] == control[key]


@pytest.mark.parametrize("schema", ["missing", "old"])
def test_keeps_older_indexes_searchable(catalog, schema):
    home, registry = catalog
    with sqlite3.connect(registry) as db:
        if schema == "missing":
            db.execute("DROP TABLE fsr_coding_vocabulary")
        else:
            db.execute("UPDATE fsr_coding_vocabulary SET digest='old'")
    prompt = "Delega a un subagent la correzione della build Kotlin su Gradle"
    control, scoped = (dossier(home, prompt, mode) for mode in ("0", "1"))
    assert scoped["coding_taxonomy"]["reason"] == (
        "facets_unavailable" if schema == "missing" else "stale_vocabulary"
    )
    assert scoped["shown_candidates"] == control["shown_candidates"]


def test_compound_scope_filters_both_lists_before_the_cut_and_falls_back():
    compound = pytest.importorskip("fastskillretrieval.compound")
    np = pytest.importorskip("numpy")
    router = compound.Router.__new__(compound.Router)
    router.names = [f"other{i:02}" for i in range(40)] + ["target"]
    router.cards = {name: ("agent", set(), set()) for name in router.names}
    router.vectors = np.array([[1.0]] * 40 + [[0.1]])

    class Model:
        def embed(self, prompts):
            return np.ones((len(prompts), 1))

    router.model = Model()
    matches = ("kotlin compiler diagnostics",) * 6
    unrelated = ("unrelated support content",) * 6
    clause = {"query": "review Kotlin build", "kind": "agent", "terms": ["kotlin", "compiler"]}
    scoped = {**clause, "coding_scope": {"names": ["target"], "terms": ["diagnostics"]}}
    with sqlite3.connect(":memory:") as db:
        router.db = db
        db.execute("CREATE VIRTUAL TABLE idx USING fts5(name UNINDEXED, kind UNINDEXED, "
                   "title, description, intent, technology, sections, aliases)")
        db.executemany("INSERT INTO idx VALUES (?, 'agent', ?, ?, ?, ?, ?, ?)",
                       ((name, *matches) for name in router.names))
        db.executemany("INSERT INTO idx VALUES (?, 'skill', ?, ?, ?, ?, ?, ?)",
                       ((f"filler{i}", *unrelated) for i in range(1000)))
        assert "target" not in list(router.ranks([clause]))[0][2]
        assert list(router.select([clause, scoped], "strict")) == [
            ("other00", False), ("target", True),
        ]
        db.execute("UPDATE idx SET title=?, description=?, intent=?, technology=?, "
                   "sections=?, aliases=? WHERE name='target'", unrelated)
        assert list(router.select([scoped], "strict")) == [("other00", False)]
