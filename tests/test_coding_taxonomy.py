import json
import shutil
import sqlite3

import pytest
from test_prompt_hook import _registry, _run, _skill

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


def fallback_case(home, prompt, mode, session, **settings):
    if mode is not None:
        settings["FSR_CODING_FALLBACK"] = mode
    out = _run(home, {"prompt": prompt, "session_id": session}, **settings)
    with sqlite3.connect(home / "learning" / "reviews.sqlite3") as db:
        raw = db.execute("SELECT dossier FROM cases WHERE session=?", (session,)).fetchone()[0]
    return out, json.loads(raw)


def test_partial_shadow_predicts_apply_without_changing_session(catalog):
    home, registry = catalog
    with sqlite3.connect(registry) as db:
        db.execute("UPDATE capability_fts SET description='verification verify check' "
                   "WHERE capability_id IN ('typescript-test','typescript-review','generalist')")
        db.execute("UPDATE capability_fts SET description='rust ownership' "
                   "WHERE capability_id='agent--rust-reviewer'")
    _skill(home, "agent--rust-reviewer", "agent instructions")
    prompt = "Verifica ownership Rust"
    base, control = fallback_case(home, prompt, "off", "base")
    shadow_out, shadow = fallback_case(home, prompt, "shadow", "shadow")
    actual_out, actual = fallback_case(home, prompt, "apply", "actual")
    assert base == shadow_out
    assert shadow["delivery"] == control["delivery"]
    forecast = shadow["coding_taxonomy"]["partial"]["shadow"]
    assert forecast == {
        "shown_candidates": actual["shown_candidates"], "delivery": actual["delivery"],
    }
    assert actual["shown_candidates"] == ["agent--rust-reviewer"]
    assert "typescript-test" in control["shown_candidates"]
    assert "agent instructions" not in actual_out["hookSpecificOutput"]["additionalContext"]
    assert actual["coding_taxonomy"]["partial"]["technology"] == "rust"
    assert actual["coding_taxonomy"]["partial"]["items"][0]["evidence"] == "name"
    # The forecast cannot consume the agent description before actual delivery.
    session = home / "sessions" / "shadow.json"
    baseline_session = home / "sessions" / "base.json"
    assert session.exists() == baseline_session.exists()
    if session.exists():
        assert session.read_bytes() == baseline_session.read_bytes()


def test_partial_empty_is_abstention_and_old_index_keeps_global_results(catalog):
    home, registry = catalog
    prompt = "Verifica lo schema Prisma"
    with sqlite3.connect(registry) as db:
        db.execute("UPDATE capability_fts SET description='verify verification check' "
                   "WHERE capability_id='generalist'")
    _, control = fallback_case(home, prompt, "off", "base")
    out, actual = fallback_case(home, prompt, "apply", "valid")
    assert control["shown_candidates"] == ["generalist"]
    assert out is None and actual["shown_candidates"] == []
    with sqlite3.connect(registry) as db:
        db.execute("UPDATE fsr_coding_vocabulary SET digest='obsolete'")
    _, old = fallback_case(home, prompt, "apply", "old")
    assert old["shown_candidates"] == control["shown_candidates"]


@pytest.mark.parametrize("prompt", [
    "Traduci «Verifica lo schema Prisma»",
    "Verifica Prisma e Redis",
    "Verifica Prisma e poi riassumi il documento",
    "Revisiona lo schema Prisma",
])
def test_partial_requires_one_unambiguous_technology_and_no_activity(catalog, prompt):
    home, _ = catalog
    _, result = fallback_case(home, prompt, "apply", "excluded")
    assert "partial" not in result["coding_taxonomy"]


def test_promotion_by_description_only_shows_name(catalog):
    home, registry = catalog
    with sqlite3.connect(registry) as db:
        db.execute("UPDATE capability_fts SET description='unrelated'")
        db.execute(
            "UPDATE capability_fts SET description=? WHERE capability_id IN "
            "('agent--kotlin-reviewer','agent--rust-reviewer','agent--kotlin-build-resolver')",
            ("ownership mutability verify check verification",),
        )
        db.execute("UPDATE capability_fts SET description='typescript ownership mutability' "
                   "WHERE capability_id IN ('typescript-review','generalist')")
        db.execute("INSERT INTO fsr_coding_facets VALUES "
                   "('technology','typescript','generalist','skill','description')")
    for name in ("typescript-review", "generalist"):
        _skill(home, name, f"Instructions for {name}.")
    prompt = "Verifica ownership mutability TypeScript"
    _, base = fallback_case(home, prompt, "off", "base")
    _, actual = fallback_case(home, prompt, "apply", "actual")
    assert "generalist" not in base["shown_candidates"][:2]
    assert set(actual["shown_candidates"][:2]) == {"generalist", "typescript-review"}
    assert actual["delivery"]["bodies"] == [{"name": "typescript-review", "status": "full"}]

    _, default = fallback_case(home, prompt, None, "default")
    assert default["shown_candidates"] == actual["shown_candidates"]
    assert default["delivery"]["bodies"] == []
    partial = default["coding_taxonomy"]["partial"]
    assert partial["mode"] == "names"
    assert all(not item["bodyEligible"] for item in partial["items"])

    _, disabled = fallback_case(home, prompt, None, "disabled", FSR_CODING_TAXONOMY="0")
    assert "coding_taxonomy" not in disabled
    assert disabled["shown_candidates"] == base["shown_candidates"]

    _, scoped = fallback_case(home, "Review TypeScript ownership mutability", None, "scoped")
    assert scoped["coding_taxonomy"]["status"] == "applied"
    assert scoped["delivery"]["bodies"] == [{"name": "typescript-review", "status": "full"}]
