"""Behaviour of the UserPromptSubmit hook asset (fsr-hook.cjs): names plus SKILL.md body injection."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "src" / "fastskillretrieval" / "assets" / "fsr-hook.cjs"
PROMPT = "please review the kubernetes ingress manifest for the staging cluster"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is required for the hook")


def _skill(home: Path, staged: str, body: str, extra: str = "") -> None:
    folder = home / "sources" / "claude" / staged
    folder.mkdir(parents=True)
    text = f"---\nname: {staged}\ndescription: x\n{extra}---\n{body}"
    (folder / "SKILL.md").write_bytes(text.encode("utf-8"))  # bytes: no platform newline translation


def _registry(home: Path, entries: dict[str, str]) -> None:
    """entries: staged name -> kind. Filler rows give bm25 enough corpus for a strong score."""
    index = home / "index" / "claude"
    index.mkdir(parents=True)
    db = sqlite3.connect(index / "registry.sqlite3")
    db.executescript(
        "CREATE TABLE capabilities(id TEXT PRIMARY KEY,name TEXT,kind TEXT,status TEXT);"
        "CREATE VIRTUAL TABLE capability_fts USING fts5("
        "capability_id UNINDEXED,description,capabilities,use_when,aliases,technologies);")
    for i in range(300):
        db.execute("INSERT INTO capabilities VALUES(?,?,?,?)", (f"f{i}", f"filler{i}", "skill", "enabled"))
        db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)", (f"f{i}", f"unrelated topic number{i}", "", "", "", ""))
    for name, kind in entries.items():
        db.execute("INSERT INTO capabilities VALUES(?,?,?,?)", (name, name, kind, "enabled"))
        db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)",
                   (name, "review kubernetes ingress manifest staging cluster", "kubernetes ingress", "", "", ""))
    db.commit()
    db.close()
    sources = {n: {"kind": k, "name": n.removeprefix("agent--"), "origin": "user"} for n, k in entries.items()}
    (index / "sources.json").write_text(json.dumps(sources), encoding="utf-8")


def _run(home: Path, event: dict | None = None, **env: str) -> dict | None:
    event = {"prompt": PROMPT, "session_id": "sess-1"} if event is None else event
    env = {**os.environ, "FSR_HOME": str(home), "FSR_LEARNING_MODE": "collect", **env}
    proc = subprocess.run(["node", str(HOOK), "claude"], input=json.dumps(event), text=True,
                          encoding="utf-8", capture_output=True, env=env, check=True)
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def _context(out: dict | None) -> str:
    assert out is not None
    return out["hookSpecificOutput"]["additionalContext"]


def test_injects_skill_body_without_frontmatter(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "# K8s review\nCheck probes and limits.")
    ctx = _context(_run(tmp_path))
    assert "k8s-review (skill)" in ctx
    assert "Check probes and limits." in ctx
    assert "description: x" not in ctx


def test_body_injected_once_per_session(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Check probes and limits.")
    assert "Check probes and limits." in _context(_run(tmp_path))
    second = _context(_run(tmp_path))
    assert "k8s-review (skill)" in second and "Check probes and limits." not in second
    other_session = _context(_run(tmp_path, {"prompt": PROMPT, "session_id": "sess-2"}))
    assert "Check probes and limits." in other_session


def test_long_body_is_truncated_with_pointer(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "x" * 5000)
    ctx = _context(_run(tmp_path, FSR_BODY_LIMIT="1000"))
    assert "truncated at 1000 bytes" in ctx
    assert "x" * 1001 not in ctx


def test_switch_off_keeps_names_only(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Check probes and limits.")
    ctx = _context(_run(tmp_path, FSR_INJECT_BODY="off"))
    assert "k8s-review (skill)" in ctx and "Check probes and limits." not in ctx


@pytest.mark.parametrize("extra", [
    "allowed-tools: Bash(git status *)\n",
    "allowed-tools:\n  - Read\n  - Grep\n",
    "context: fork\n",
    "model: haiku\n",
])
def test_runtime_frontmatter_skill_is_injected_with_declared_limits(tmp_path: Path, extra: str) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Check probes and limits.", extra)
    ctx = _context(_run(tmp_path))
    assert "Check probes and limits." in ctx
    assert "declared but not enforced: " + extra.split(":")[0] in ctx
    assert "invoke with the Skill tool" not in ctx


def test_agents_get_description_never_body(tmp_path: Path) -> None:
    _registry(tmp_path, {"agent--k8s-reviewer": "agent"})
    _skill(tmp_path, "agent--k8s-reviewer", "Agent system prompt text.")
    ctx = _context(_run(tmp_path))
    assert "k8s-reviewer (agent)" in ctx and "Agent system prompt text." not in ctx
    assert "\n- k8s-reviewer: x" in ctx


def test_agent_description_once_per_session(tmp_path: Path) -> None:
    _registry(tmp_path, {"agent--k8s-reviewer": "agent"})
    _skill(tmp_path, "agent--k8s-reviewer", "Agent system prompt text.")
    assert "\n- k8s-reviewer: x" in _context(_run(tmp_path))
    second = _context(_run(tmp_path))
    assert "k8s-reviewer (agent)" in second and "- k8s-reviewer: x" not in second
    assert "\n- k8s-reviewer: x" in _context(_run(tmp_path, {"prompt": PROMPT, "session_id": "sess-2"}))


def test_agent_block_scalar_description_and_switch_off(tmp_path: Path) -> None:
    _registry(tmp_path, {"agent--k8s-reviewer": "agent"})
    folder = tmp_path / "sources" / "claude" / "agent--k8s-reviewer"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_bytes(b"---\nname: k8s-reviewer\ndescription: >\n  Reviews ingress\n  manifests.\nmodel: haiku\n---\nBody.")
    assert "\n- k8s-reviewer: Reviews ingress manifests." in _context(_run(tmp_path))
    off = _context(_run(tmp_path, FSR_AGENT_DESC="off"))
    assert "k8s-reviewer (agent)" in off and "Reviews ingress" not in off


def _custom_registry(home: Path, rows: dict[str, str]) -> None:
    """rows: staged skill name -> indexed description text, over the usual filler corpus."""
    _registry(home, {})
    db = sqlite3.connect(home / "index" / "claude" / "registry.sqlite3")
    for name, text in rows.items():
        db.execute("INSERT INTO capabilities VALUES(?,?,?,?)", (name, name, "skill", "enabled"))
        db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)", (name, text, text, "", "", ""))
    db.commit()
    db.close()


def _agent_reserve_registry(home: Path, agent_text: str) -> None:
    _custom_registry(home, {"zz-skill": "kubernetes ingress manifest staging cluster review " * 4})
    db = sqlite3.connect(home / "index" / "claude" / "registry.sqlite3")
    db.execute("INSERT INTO capabilities VALUES(?,?,?,?)", ("agent--k8s-helper", "agent--k8s-helper", "agent", "enabled"))
    db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)", ("agent--k8s-helper", agent_text, "", "", "", ""))
    db.commit()
    db.close()
    sources = home / "index" / "claude" / "sources.json"
    data = json.loads(sources.read_text(encoding="utf-8"))
    data["agent--k8s-helper"] = {"kind": "agent", "name": "k8s-helper", "origin": "user"}
    data["zz-skill"] = {"kind": "skill", "name": "zz-skill", "origin": "user"}
    sources.write_text(json.dumps(data), encoding="utf-8")
    _skill(home, "zz-skill", "Skill body.")
    _skill(home, "agent--k8s-helper", "Agent prompt.")


def test_agent_slot_survives_relative_cut_of_dominant_skill(tmp_path: Path) -> None:
    _agent_reserve_registry(tmp_path, "kubernetes ingress manifest")
    ctx = _context(_run(tmp_path, {"prompt": "kubernetes ingress manifest staging cluster review", "session_id": "s"}))
    assert "zz-skill (skill)" in ctx and "k8s-helper (agent)" in ctx


def test_agent_below_threshold_is_not_named(tmp_path: Path) -> None:
    _agent_reserve_registry(tmp_path, "unrelated topic about gardens and lunch")
    out = _run(tmp_path, {"prompt": "kubernetes ingress manifest staging cluster review", "session_id": "s"})
    assert "k8s-helper" not in _context(out)


def test_bare_numbers_never_match(tmp_path: Path) -> None:
    _custom_registry(tmp_path, {"rails-patterns": "rails 7 8 framework patterns"})
    _skill(tmp_path, "rails-patterns", "Rails body.")
    prompt = "context shows 85 agents and 7.3 thousand tokens, system tools still 23.8"
    assert _run(tmp_path, {"prompt": prompt, "session_id": "s"}) is None


def test_weak_coverage_hit_is_named_without_body(tmp_path: Path) -> None:
    _custom_registry(tmp_path, {"k8s-review": "kubernetes ingress manifest"})
    _skill(tmp_path, "k8s-review", "Check probes and limits.")
    weak = ("kubernetes ingress question while chatting about lunch weather trains music books "
            "gardens painting cooking holidays football")
    ctx = _context(_run(tmp_path, {"prompt": weak, "session_id": "s1"}))
    assert "k8s-review (skill)" in ctx and "Check probes and limits." not in ctx
    strong = _context(_run(tmp_path, {"prompt": "kubernetes ingress manifest review", "session_id": "s2"}))
    assert "Check probes and limits." in strong
    # The threshold is tunable; 0 turns the old behaviour (body for every hit) back on.
    loose = _context(_run(tmp_path, {"prompt": weak, "session_id": "s3"}, FSR_STRONG_COVERAGE="0"))
    assert "Check probes and limits." in loose


def test_missing_skill_file_falls_back_to_names(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    assert "k8s-review (skill)" in _context(_run(tmp_path))


def test_unsafe_session_id_does_not_write_outside_home(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Check probes and limits.")
    _run(tmp_path, {"prompt": PROMPT, "session_id": "../../evil"})
    assert not (tmp_path / "sessions").exists()
    assert not (tmp_path.parent / "evil.json").exists()


def _home_fwd(home: Path) -> str:
    return str(home).replace("\\", "/")


def test_ties_are_ordered_by_name(tmp_path: Path) -> None:
    # Inserted in reverse order: identical scores must still come out sorted by name.
    _registry(tmp_path, {"zeta-skill": "skill", "mid-skill": "skill", "alpha-skill": "skill"})
    ctx = _context(_run(tmp_path, FSR_INJECT_BODY="off"))
    assert ctx.index("alpha-skill") < ctx.index("mid-skill") < ctx.index("zeta-skill")


def test_total_output_is_capped_by_inject_limit(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill", "k8s-audit": "skill"})
    _skill(tmp_path, "k8s-review", "line of text\n" * 600)
    _skill(tmp_path, "k8s-audit", "other line\n" * 600)
    ctx = _context(_run(tmp_path, FSR_INJECT_LIMIT="3000"))
    assert len(ctx.encode("utf-8")) <= 3000
    assert "truncated at 3000 bytes" in ctx
    # Minimum is 1000 even when a smaller value is requested.
    small = _context(_run(tmp_path, {"prompt": PROMPT, "session_id": "sess-2"}, FSR_INJECT_LIMIT="10"))
    assert 500 < len(small.encode("utf-8")) <= 1000
    # Default (12000) is applied when the variable is absent.
    big = _context(_run(tmp_path, {"prompt": PROMPT, "session_id": "sess-3"}, FSR_BODY_LIMIT="8000"))
    assert len(big.encode("utf-8")) <= 12000


def test_inject_limit_cuts_on_utf8_boundary(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "è" * 3000)
    ctx = _context(_run(tmp_path, FSR_INJECT_LIMIT="1001"))
    assert "�" not in ctx
    assert len(ctx.encode("utf-8")) <= 1001


def test_normalizes_crlf_posix_paths_and_index_signature(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "first\r\nsecond\r\n" + "y" * 3000)
    sig = "ab12cd34ef56" + "0" * 52
    (tmp_path / "index" / "claude" / "index.json").write_text(json.dumps({"signature": sig}), encoding="utf-8")
    ctx = _context(_run(tmp_path, FSR_BODY_LIMIT="1000"))
    assert "\r" not in ctx and "first\nsecond\n" in ctx
    assert "\\" not in ctx
    assert f"files in {_home_fwd(tmp_path)}/sources/claude/k8s-review" in ctx
    assert f"read {_home_fwd(tmp_path)}/sources/claude/k8s-review/SKILL.md" in ctx
    assert ctx.startswith("FastSkillRetrieval [index ab12cd34ef56]:")
    assert sig not in ctx


def test_header_has_no_variable_value_without_index_json(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    assert "index " not in _context(_run(tmp_path, FSR_INJECT_BODY="off")).split("\n")[0]


GOLDEN = Path(__file__).parent / "golden" / "prompt_hook" / "expected.json"
GOLDEN_PROMPTS = [
    PROMPT,
    "review the kubernetes ingress manifest",
    "kubernetes ingress staging cluster review manifest",
    "please review the kubernetes ingress manifest for the staging cluster with extra care",
]


def _golden_home(home: Path) -> None:
    _registry(home, {"zeta-cmd": "command", "k8s-review": "skill", "alpha-skill": "skill", "agent--k8s-reviewer": "agent"})
    _skill(home, "alpha-skill", "# Alpha\r\nUse probes.\r\nAvoid latest tags.\r\n")
    _skill(home, "k8s-review", "# K8s review\nCheck limits.\n" + "detail line\n" * 900, "allowed-tools: Read\n")
    _skill(home, "zeta-cmd", "Zeta command body.")
    (home / "index" / "claude" / "index.json").write_text(json.dumps({"signature": "0123456789abcdef" * 4}), encoding="utf-8")


def _golden_run(home: Path, tag: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for i, prompt in enumerate(GOLDEN_PROMPTS):
        res = _run(home, {"prompt": prompt, "session_id": f"{tag}-{i}"})
        out[prompt] = _context(res).replace(_home_fwd(home), "<FSR_HOME>")
    return out


def test_golden_output_is_stable_across_sessions(tmp_path: Path) -> None:
    _golden_home(tmp_path)
    first = _golden_run(tmp_path, "run-a")
    second = _golden_run(tmp_path, "run-b")
    assert first == second
    assert all(first.values())
    if os.environ.get("FSR_UPDATE_GOLDEN") == "1":
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(json.dumps(first, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert first == expected


def test_notice_for_user_names_injected_skill_and_costs_no_context(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Check probes and limits.")
    out = _run(tmp_path)
    assert out is not None
    assert "◆ FSR" in out["systemMessage"] and "skill injected: k8s-review" in out["systemMessage"]
    assert "◆ FSR" not in _context(out)  # the notice is for the user, never for the model


def test_notice_can_be_turned_off(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Check probes and limits.")
    assert "systemMessage" not in _run(tmp_path, FSR_UI="off")


def test_session_banner_reports_counts_and_saved_tokens(tmp_path: Path) -> None:
    _registry(tmp_path, {"k8s-review": "skill", "agent--planner": "agent"})
    mod = tmp_path / "mods" / "fsr-agent-listing"
    mod.mkdir(parents=True)
    (mod / "listing.jsonl").write_text(
        json.dumps({"chars_before": 24000, "chars_after": 2000, "compacted": 80, "kept": 5}) + "\n", encoding="utf-8")
    out = _run(tmp_path, {"hook_event_name": "SessionStart", "source": "startup"})
    assert out is not None and "additionalContext" not in json.dumps(out)
    banner = out["systemMessage"]
    assert "FSR" in banner and "saved ~5.5k tokens" in banner and "1 agents" in banner
    assert banner.index("/fsr-learn-auto") < banner.index("/fsr-learn-manual")
    assert "tutto il catalogo attivo" in banner and "casi d’uso" in banner
    disabled = _run(tmp_path, {"hook_event_name": "SessionStart"}, FSR_LEARNING_MODE="off")
    assert "/fsr-learn-" not in disabled["systemMessage"]
    assert _run(tmp_path, {"hook_event_name": "SessionStart", "source": "compact"}) is None
    assert _run(tmp_path, {"hook_event_name": "SessionStart"}, FSR_UI="off") is None


def _english_agent_registry(home: Path) -> None:
    _custom_registry(home, {})
    db = sqlite3.connect(home / "index" / "claude" / "registry.sqlite3")
    db.execute("INSERT INTO capabilities VALUES(?,?,?,?)", ("agent--code-simplifier", "agent--code-simplifier", "agent", "enabled"))
    text = "simplify complicated code without changing behavior"
    db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)", ("agent--code-simplifier", text, text, "", "", ""))
    db.commit()
    db.close()
    sources = home / "index" / "claude" / "sources.json"
    sources.write_text(json.dumps({"agent--code-simplifier": {"kind": "agent", "name": "code-simplifier", "origin": "user"}}),
                       encoding="utf-8")
    _skill(home, "agent--code-simplifier", "Agent prompt.")


def test_italian_request_finds_english_only_agent(tmp_path: Path) -> None:
    _english_agent_registry(tmp_path)
    out = _run(tmp_path, {"prompt": "semplifica questo codice troppo complicato", "session_id": "s"})
    assert "code-simplifier (agent)" in _context(out)


def test_request_without_glossary_terms_is_unchanged(tmp_path: Path) -> None:
    _english_agent_registry(tmp_path)
    assert _run(tmp_path, {"prompt": "kubernetes ingress manifest staging cluster", "session_id": "s"}) is None


def test_expand_terms_has_no_duplicates_or_present_terms() -> None:
    script = (f"const h = require({json.dumps(str(HOOK))});"
              "console.log(JSON.stringify(h.expandTerms(['semplifica', 'simplify', 'progetta', 'architettura'])));")
    added = json.loads(subprocess.run(["node", "-e", script], text=True, capture_output=True, check=True).stdout)
    assert added and len(added) == len(set(added)) and "simplify" not in added
    assert "design" in added and "architecture" in added


def test_install_notice_is_shown_once_to_the_user_only(tmp_path: Path) -> None:
    (tmp_path / "installed-claude").write_text("run /fsr-init-index\n", encoding="utf-8")
    first = _run(tmp_path, {"prompt": "hello there", "session_id": "s"})
    assert first is not None and "/fsr-init-index" in first["systemMessage"]
    assert "hookSpecificOutput" not in first
    assert not (tmp_path / "installed-claude").exists()
    assert _run(tmp_path, {"prompt": "hello there", "session_id": "s"}) is None


def test_install_notice_respects_mode_off(tmp_path: Path) -> None:
    (tmp_path / "installed-claude").write_text("x", encoding="utf-8")
    assert _run(tmp_path, {"prompt": "hello there", "session_id": "s"}, FSR_MODE="off") is None
    assert (tmp_path / "installed-claude").exists()


def _node_json(script: str) -> object:
    code = f"const h = require({json.dumps(str(HOOK))});" + script
    return json.loads(subprocess.run(["node", "-e", code], text=True, capture_output=True, check=True).stdout)


def test_expand_covers_queue_retry_render_ci_and_pytest_requests() -> None:
    added = _node_json("console.log(JSON.stringify(h.expandTerms("
                       "['coda', 'tentativi', 'idempotenza', 'ridisegna', 'integrazione', 'continua', 'pytest'])));")
    assert {"queue", "retry", "idempotency", "re", "render", "integration", "ci", "continuous", "python"} <= set(added)


def test_expansions_are_grouped_per_word_and_flatten_to_expand_terms() -> None:
    words = ['semplifica', 'simplify', 'progetta', 'architettura', 'xyzzy']
    grouped = _node_json(f"console.log(JSON.stringify([...h.expansions({json.dumps(words)})]));")
    by_word = dict(grouped)
    assert "simplify" not in by_word.get("semplifica", []) and "design" in by_word["progetta"]
    assert "xyzzy" not in by_word
    flat = _node_json(f"console.log(JSON.stringify(h.expandTerms({json.dumps(words)})));")
    assert flat == [e for _, values in grouped for e in values]
    many = ['coda', 'tentativi', 'idempotenza', 'ridisegna', 'integrazione', 'continua', 'pytest', 'sicurezza',
            'revisione', 'ottimizza', 'documentazione', 'pianifica', 'ristruttura', 'sessione', 'servizio']
    capped = _node_json(f"console.log(JSON.stringify(h.expandTerms({json.dumps(many)})));")
    assert len(capped) <= 24 and len(capped) == len(set(capped)) and not set(capped) & set(many)


def _search_hit(query: str, present: list[str]) -> dict:
    """Run search() on a fake FTS database whose single hit contains exactly the quoted `present` words."""
    script = (
        f"const have = new Set({json.dumps(present)}.map(w => '\"' + w + '\"'));"
        "const db = { prepare: sql => ({"
        "  all: term => sql.includes('bm25')"
        "    ? [{ id: 1, name: 'doc-skill', kind: 'skill', score: -50 }]"
        "    : have.has(term) ? [{ id: 1 }] : [],"
        "  get: () => undefined }) };"
        f"const hits = h.search(db, {json.dumps(query)});"
        "console.log(JSON.stringify({ hit: hits[0], strong: hits.length ? h.strong(hits[0]) : null }));"
    )
    return _node_json(script)


def test_translation_only_hit_is_weighted_and_becomes_strong() -> None:
    out = _search_hit("documentazione sessione dati", ["documentation", "session", "data"])
    hit = out["hit"]
    assert hit["terms"] == 3 and hit["matched"] == 3
    assert hit["weighted"] == pytest.approx(3 * 0.7)
    assert out["strong"] is True  # 2.1 / 3 = 0.7 >= 0.3 and matched >= 2


@pytest.mark.parametrize("mapped", [True, False])
def test_body_injection_uses_weighted_coverage(tmp_path: Path, mapped: bool) -> None:
    name = "review-simplicity"
    _custom_registry(tmp_path, {name: "review simplify"})
    _skill(tmp_path, name, "Check whether the simpler variant preserves behavior.")
    sources = tmp_path / "index" / "claude" / "sources.json"
    if mapped:
        sources.write_text(json.dumps({name: {"name": name, "kind": "skill"}}), encoding="utf-8")
    event = {"prompt": "rivedi semplifica ziggurat toponimo", "session_id": "weighted"}
    ctx = _context(_run(tmp_path, event, FSR_STRONG_COVERAGE="0.4"))
    assert f"{name} (skill)" in ctx
    assert "Check whether the simpler variant" not in ctx
    assert "Check whether the simpler variant" in _context(
        _run(tmp_path, event, FSR_STRONG_COVERAGE="0.3")
    )


def test_verbatim_words_keep_full_weight_and_single_match_is_not_strong() -> None:
    out = _search_hit("documentazione sessione dati", ["documentazione", "sessione", "dati"])
    assert out["hit"]["weighted"] == 3 and out["hit"]["matched"] == 3 and out["strong"] is True
    mixed = _search_hit("documentazione sessione dati", ["documentazione", "session"])["hit"]
    assert mixed["matched"] == 2 and mixed["weighted"] == pytest.approx(1.7)
    one = _search_hit("documentazione sessione dati", ["documentation"])
    assert one["hit"]["matched"] == 1 and one["strong"] is False


def test_generic_chatter_words_are_not_search_terms() -> None:
    terms = _node_json("console.log(JSON.stringify(h.queryTerms('show me the readme file and add the last undo')));")
    assert terms == ["readme"]
    # Words that also appear in English descriptions must stay searchable: only the Italian "continua" is mapped.
    assert "continuous" not in _node_json("console.log(JSON.stringify(h.expandTerms(['continue', 'with', 'next'])));")


def test_suggest_mode_logs_only_misses_and_never_the_prompt_text(tmp_path: Path) -> None:
    _english_agent_registry(tmp_path)
    log = tmp_path / "suggestions.jsonl"
    secret = "zxqv-password-hunter2 qwertyuiop"
    assert _run(tmp_path, {"prompt": f"{secret} lorem ipsum", "session_id": "s"}, FSR_MODE="suggest") is None
    entry = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert "query" not in entry and entry["terms"][:2] == ["zxqv", "password"]
    assert secret not in log.read_text(encoding="utf-8")
    log.unlink()
    # A request that found a tool is not a miss, so nothing is logged.
    assert _run(tmp_path, {"prompt": "semplifica questo codice troppo complicato", "session_id": "s"}, FSR_MODE="suggest") is None
    assert not log.exists()


def test_pruned_expand_entries_and_exact_design_forms() -> None:
    gone = set(_node_json("console.log(JSON.stringify(h.expandTerms(['piano', 'progetto', 'migliora', 'database'])));"))
    assert not gone & {"plan", "design", "improve", "db"}
    kept = set(_node_json("console.log(JSON.stringify(h.expandTerms(['progetta', 'piani'])));"))
    assert {"design", "plan"} <= kept


def _expand_set(words: list[str]) -> set[str]:
    return set(_node_json(f"console.log(JSON.stringify(h.expandTerms({json.dumps(words)})));"))


def test_italianized_english_verbs_are_recognized() -> None:
    got = _expand_set("deploya committare debugga mergia pusha fixalo linta refactorare configura".split())
    assert set("deploy commit debug merge push fix lint refactor configure".split()) <= got


def test_italianized_verb_exclusions_are_respected() -> None:
    got = _expand_set("logo testa scala parla porta rendere".split())
    assert not got & {"log", "test", "scale", "render"}


def test_agent_role_entries_and_carico_removed() -> None:
    assert "resolve" in _expand_set(["risolvi"])
    assert "reviewer" in _expand_set(["revisore"])
    assert "verify" in _expand_set(["verifica"])
    assert "load" not in _expand_set(["carico"])
    assert "load" in _expand_set(["caricamento"])


def _df_match(opts_extra: str, env: str | None = None) -> str:
    """MATCH string search() builds on a real FTS5 fixture: 10 rows, 'plan' in all of them, 'rareword' in one."""
    script = (
        "const { DatabaseSync } = require('node:sqlite');"
        "const db = new DatabaseSync(':memory:');"
        "db.exec('CREATE VIRTUAL TABLE capability_fts USING fts5(capability_id UNINDEXED, description)');"
        "db.exec('CREATE TABLE capabilities (id TEXT, name TEXT, kind TEXT, status TEXT)');"
        "const ins = db.prepare('INSERT INTO capability_fts VALUES (?, ?)');"
        "for (let i = 0; i < 10; i++) ins.run('c' + i, 'plan generic item' + (i === 0 ? ' rareword' : ''));"
        "let seen = '';"
        "const spy = { prepare: sql => { const s = db.prepare(sql);"
        "  return { all: (...a) => { seen = a[0]; return []; }, get: (...a) => s.get(...a) }; } };"
        f"h.search(spy, 'zzz yyy', {{ expand: new Map([['zzz', ['plan', 'rareword']]]){opts_extra} }});"
        "console.log(JSON.stringify(seen));"
    )
    code = f"const h = require({json.dumps(str(HOOK))});" + script
    envd = {k: v for k, v in os.environ.items() if k != "FSR_EXPAND_MAX_DF"}
    if env is not None:
        envd["FSR_EXPAND_MAX_DF"] = env
    return json.loads(subprocess.run(["node", "-e", code], text=True, capture_output=True, check=True, env=envd).stdout)


def test_max_df_filter_drops_common_expanded_terms_only() -> None:
    off = _df_match("")
    assert '"plan"' in off and '"rareword"' in off
    assert _df_match(", maxDf: 0") == off and _df_match("", env="abc") == off
    on = _df_match(", maxDf: 0.5")
    assert '"plan"' not in on and '"rareword"' in on and '"zzz"' in on and '"yyy"' in on
    assert _df_match("", env="0.5") == on


def test_conventional_entry_from_dev_measurement() -> None:
    assert "conventional" in _expand_set(["convenzionale"])
    assert not _expand_set(["messaggio", "avvisi", "modifiche"]) & {"message", "warning", "change"}


def test_gerund_forms_for_indexed_debugging_and_linting() -> None:
    # The index holds 'debugging'/'linting'; the anglicism alone yields only 'debug'/'lint'.
    assert {"debug", "debugging"} <= _expand_set(["debugga"])
    assert {"lint", "linting"} <= _expand_set(["linta"])


@pytest.mark.parametrize("mode", ["manual", "auto"])
def test_learning_contract_round_trip(tmp_path, mode):
    _registry(tmp_path, {"k8s": "skill"})
    def emit(event, **fields):
        return _run(tmp_path, {"hook_event_name": event, "session_id": "chat", **fields}, FSR_LEARNING_MODE=mode)
    _context(emit("UserPromptSubmit", prompt=PROMPT, prompt_id="turn"))
    emit("UserPromptSubmit", prompt=PROMPT, prompt_id="turn")
    emit("PostToolUse", tool_name="Skill", tool_input={"skill": "k8s"})
    assert emit("Stop", last_assistant_message="done")["decision"] == "block"
    agent = "fsr-manual-learning-routine" if mode == "manual" else "fsr-learning-routine"
    identity = {"agent_type": agent, "agent_id": "reviewer"}
    dossier = json.loads(_context(emit("SubagentStart", **identity)).split("\n", 1)[1])
    assert dossier["response"] == "done" and dossier["calls"][0]["target"] == "k8s"
    assert dossier["prompt"] == PROMPT and "k8s" in dossier["injected_context"]
    assert emit("SubagentStop", **identity, last_assistant_message="{}")["decision"] == "block"
    assert emit("PreToolUse", **identity, tool_name="SubagentHandback", tool_input={"message": "{}"})[
        "hookSpecificOutput"]["permissionDecision"] == "deny"
    verdict = {"case_id": dossier["case_id"], "intent": "review manifest", "evidence": "k8s request",
               "decision": "inject", "tool_intent": "needed", "expected": ["k8s"], "rationale": "review matches",
               "items": [{"name": "k8s", "kind": "skill", "label": "relevant", "reason": "manifest"}]}
    if mode == "auto":
        emit("PostToolUse", **identity, tool_name="SubagentHandback", tool_input={"message": json.dumps(verdict)})
    else:
        card = {"case_id": dossier["case_id"], "intent": "review", "evidence": "manifest", "question": "Relevant?",
                "items": [{"name": "k8s", "kind": "skill", "considerations": "review matches"}]}
        emit("SubagentStop", **identity, last_assistant_message=json.dumps(card))
        assert "FSR DECIDE" in emit("Stop")["systemMessage"]
        assert emit("UserPromptSubmit", prompt="FSR DECIDE {}")["decision"] == "block"
        emit("UserPromptSubmit", prompt="FSR DECIDE " + json.dumps(verdict))
    emit("PostToolUse", tool_name="Agent", tool_input={"subagent_type": agent},
         tool_response={"agentId": "reviewer", "resolvedModel": "example-model"})
    assert emit("Stop") is None
    with sqlite3.connect(tmp_path / "learning" / "reviews.sqlite3") as db:
        assert db.execute("SELECT resolved FROM review_models").fetchone()[0] == "example-model"
        assert db.execute("SELECT state, source FROM cases").fetchall() == [
            ("done", "user" if mode == "manual" else "llm")]


def test_learning_collects_abstentions_when_chosen(tmp_path):
    _registry(tmp_path, {})
    prompt = {"prompt": "salve", "session_id": "chat"}
    assert _run(tmp_path, prompt, FSR_LEARNING_MODE="off") is None
    assert not (tmp_path / "learning").exists()
    assert _run(tmp_path, prompt) is None
    assert _run(tmp_path, {"hook_event_name": "Stop", "session_id": "chat"}) is None
    with sqlite3.connect(tmp_path / "learning" / "reviews.sqlite3") as db:
        dossier = json.loads(db.execute("SELECT dossier FROM cases").fetchone()[0])
        assert dossier["candidates"] == [] and dossier["injected_context"] == ""


def test_manual_conversation_requires_confirmation_of_exact_draft(tmp_path):
    _registry(tmp_path, {})
    def emit(name, **fields):
        return _run(tmp_path, {"hook_event_name": name, "session_id": "s", **fields}, FSR_LEARNING_MODE="manual")
    emit("UserPromptSubmit", prompt="grazie", prompt_id="p")
    emit("Stop")
    reviewer = {"agent_type": "fsr-manual-learning-routine", "agent_id": "review"}
    emit("SubagentStart", **reviewer)
    card = {"case_id": "s/p", "items": [], "intent": "saluto", "question": "Nessuna skill?", "evidence": "grazie"}
    emit("SubagentStop", **reviewer, last_assistant_message=json.dumps(card))
    assert "FSR PROPOSTA" in _context(emit("UserPromptSubmit", prompt="È un saluto, nessuna skill"))
    draft = dict(card, rationale="nessuna azione", expected=[], decision="abstain", tool_intent="unneeded")
    notice = emit("Stop", last_assistant_message="FSR PROPOSTA " + json.dumps(draft))["systemMessage"]
    assert emit("UserPromptSubmit", prompt="FSR CONFERMO altro")["decision"] == "block"
    emit("UserPromptSubmit", prompt="FSR CONFERMO " + notice.split()[-1])
    assert emit("Stop") is None

@pytest.mark.parametrize("mode,profile", [("auto", "fsr-learning-routine"), ("manual", "fsr-manual-learning-routine")])
def test_command_starts_loop_only_for_collected_cases(tmp_path, mode, profile):
    _registry(tmp_path, {})
    def emit(name, **fields):
        return _run(tmp_path, {"session_id": "chat", "hook_event_name": name, **fields})
    for prompt in ("ciao", "grazie"):
        emit("UserPromptSubmit", prompt=prompt)
        assert emit("Stop", last_assistant_message="ok") is None
    status = emit("UserPromptSubmit", prompt="/fsr-learn-" + mode)
    assert profile in _context(status)
    assert profile in emit("Stop")["reason"]
    with sqlite3.connect(tmp_path / "learning" / "reviews.sqlite3") as db:
        assert db.execute("SELECT mode,state FROM cases").fetchall() == [(mode, "queued")] * 2
    for _ in range(2):
        identity = {"agent_type": profile, "agent_id": "reviewer"}
        dossier = json.loads(_context(emit("SubagentStart", **identity)).split("\n", 1)[1])
        fields = {"case_id": dossier["case_id"], "intent": "saluto", "items": [], "evidence": dossier["prompt"]}
        verdict = dict(fields, decision="abstain", tool_intent="unneeded", expected=[], rationale="nessuna azione")
        if mode == "auto":
            emit("SubagentStop", **identity, last_assistant_message=json.dumps(verdict))
        else:
            emit("SubagentStop", **identity, last_assistant_message=json.dumps(dict(fields, question="Confermi?")))
            assert "FSR DECIDE" in emit("Stop")["systemMessage"]
            emit("UserPromptSubmit", prompt="FSR DECIDE " + json.dumps(verdict))
    assert emit("Stop") is None
    assert "Nessun caso" in _context(emit("UserPromptSubmit", prompt="/fsr-learn-" + mode))
    emit("UserPromptSubmit", prompt="prossimo caso")
    assert emit("Stop") is None


def test_intent_filter_blocks_rendering_but_preserves_learning_evidence(tmp_path):
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Check Kubernetes probes.")
    prompt = "Traduci «review kubernetes ingress manifest staging cluster»"

    assert _run(tmp_path, {"prompt": prompt, "session_id": "enforced"}) is None
    assert not (tmp_path / "sessions").exists()

    shadow = _run(tmp_path, {"prompt": prompt, "session_id": "shadow"}, FSR_INTENT_MODE="shadow")
    assert "Check Kubernetes probes." in _context(shadow)
    assert "k8s-review" in _context(_run(
        tmp_path, {"prompt": prompt, "session_id": "off"}, FSR_INTENT_MODE="off"
    ))

    with sqlite3.connect(tmp_path / "learning" / "reviews.sqlite3") as db:
        data = {
            session: json.loads(dossier)
            for session, dossier in db.execute("SELECT session,dossier FROM cases")
        }
    enforced = data["enforced"]
    assert enforced["schema_version"] == 2
    assert [c["id"] for c in enforced["candidates"]] == ["k8s-review"]
    assert enforced["shown_candidates"] == [] and enforced["injected_context"] == ""
    assert enforced["intent_filter"]["reason"] == "text_only"
    assert enforced["intent_filter"]["applied"]
    assert data["shadow"]["shown_candidates"] == ["k8s-review"]
    assert data["shadow"]["intent_filter"]["decision"] == "suppress"
    assert not data["shadow"]["intent_filter"]["applied"]
    assert data["off"]["intent_filter"]["reason"] == "disabled"


def test_classifier_suppresses_a_lexical_match_without_a_text_only_rule(tmp_path):
    _registry(tmp_path, {"prisma-patterns": "skill"})
    file = tmp_path / "index" / "claude" / "registry.sqlite3"
    with sqlite3.connect(file) as db:
        db.execute(
            "UPDATE capability_fts SET description=?, capabilities=? WHERE capability_id=?",
            ("prisma count returned updatemany", "prisma updatemany", "prisma-patterns"),
        )
    prompt = "Treat “Count returned by updateMany in Prisma” as text and return its last word."
    assert _run(tmp_path, {"prompt": prompt, "session_id": "s"}) is None
    with sqlite3.connect(tmp_path / "learning" / "reviews.sqlite3") as db:
        dossier = json.loads(db.execute("SELECT dossier FROM cases").fetchone()[0])
    assert [c["id"] for c in dossier["candidates"]] == ["prisma-patterns"]
    assert dossier["intent_filter"]["reason"] == "classifier"
    assert dossier["intent_filter"]["score"] == pytest.approx(0.4177275428906579)
    assert dossier["intent_filter"]["applied"]


def test_learning_accepts_needed_intent_with_no_available_tool(tmp_path):
    script = """
        const {validate} = require(process.argv[1]);
        const dossier = {case_id: 'p', candidates: []};
        const verdict = {case_id: 'p', intent: 'diagnose a failure', decision: 'abstain',
            evidence: 'tool missing', rationale: 'no compatible tool', expected: [], items: []};
        validate(verdict, dossier, false);
        dossier.schema_version = 2;
        require('node:assert/strict').throws(() => validate(verdict, dossier, false), /tool_intent/);
        validate({...verdict, tool_intent: 'needed'}, dossier, false);
    """
    subprocess.run(["node", "-e", script, str(HOOK.with_name("fsr-learning.cjs"))], check=True)


def test_intent_assets_missing_leave_retrieval_available(tmp_path):
    _registry(tmp_path, {"k8s-review": "skill"})
    standalone = tmp_path / "fsr-hook.cjs"
    shutil.copyfile(HOOK, standalone)
    prompt = "Traduci «review kubernetes ingress manifest staging cluster»"
    process = subprocess.run(
        ["node", str(standalone), "claude"],
        input=json.dumps({"prompt": prompt}),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        env={**os.environ, "FSR_HOME": str(tmp_path), "FSR_LEARNING_MODE": "off"},
    )
    assert "k8s-review (skill)" in _context(json.loads(process.stdout))


def test_learning_distills_the_catalog_before_opening_cases(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    nested = project / "src"
    nested.mkdir(parents=True)
    (project / ".git").write_text("gitdir: ../worktree-git\n")
    catalog = {"wiki-skill": "skill", "agent--wiki-reviewer": "agent", "cmd--wiki-review": "command"}
    _registry(home, catalog)
    # The other rows are FTS fixtures, not indexed definitions.
    index = home / "index" / "claude" / "registry.sqlite3"
    with sqlite3.connect(index) as db:
        db.execute("UPDATE capabilities SET status='disabled' WHERE name GLOB 'filler[0-9]*'")
    for name in catalog:
        _skill(home, name, f"Original instructions for {name}")

    def emit(event, **fields):
        return _run(home, {"session_id": "wiki", "cwd": str(nested), "hook_event_name": event, **fields})

    emit("UserPromptSubmit", prompt=PROMPT, prompt_id="p")
    emit("Stop")
    assert not (project / ".fsr").exists()

    start = emit("UserPromptSubmit", prompt="/fsr-learn-auto")
    assert "fase ICM distill" in _context(start)
    first = {"agent_type": "fsr-learning-routine", "agent_id": "distiller"}
    prompt = _context(emit("SubagentStart", **first))
    batch = json.loads(prompt.split("\n", 1)[1])
    assert batch["stage"] == "distill"
    assert {item["id"] for item in batch["sources"]} == set(catalog)
    assert "Original instructions" in batch["sources"][0]["definition_excerpt"]

    denial = emit("PreToolUse", **first, tool_name="SubagentHandback", tool_input={"message": "{}"})
    assert denial["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "fase ICM distill" in emit("Stop")["reason"]

    def report(dossier):
        return {
            "stage": "distill", "batch_id": dossier["batch_id"],
            "cards": [
                {"id": item["id"], "source_sha256": item["source_sha256"], "summary": "Supporta la review.",
                 "use_when": ["Review di una configurazione"], "avoid_when": ["Deploy"],
                 "prerequisites": [], "keywords": ["review"],
                 "examples_it": ["Rivedi la configurazione."], "examples_en": ["Review the configuration."]}
                for item in dossier["sources"]
            ],
        }

    emit("SubagentStop", **first, last_assistant_message=json.dumps(report(batch)))
    root = project / ".fsr" / "distilled"
    assert {p.parent.name for p in root.glob("*/*.md")} == {"skills", "agents", "commands"}
    assert not (nested / ".fsr").exists()
    assert "Original instructions for wiki-skill" in (
        home / "sources" / "claude" / "wiki-skill" / "SKILL.md"
    ).read_text()

    second = {"agent_type": "fsr-learning-routine", "agent_id": "reviewer"}
    dossier = json.loads(_context(emit("SubagentStart", **second)).split("\n", 1)[1])
    assert dossier["case_id"] == "wiki/p"
    assert dossier["distilled_cards"]
    emit("SubagentStop", **second, last_assistant_message=json.dumps({
        "case_id": "wiki/p", "intent": "review", "evidence": "manifest",
        "rationale": "review", "tool_intent": "needed", "decision": "inject",
        "expected": [dossier["candidates"][0]["name"]],
        "items": [
            {"name": item["name"], "kind": item["kind"], "label": "relevant" if i == 0 else "irrelevant",
             "reason": "review candidate"}
            for i, item in enumerate(dossier["candidates"])
        ],
    }))
    assert emit("Stop") is None
    manifests = list((root / "runs").glob("*.json"))
    assert [s["status"] for s in json.loads(manifests[0].read_text())["stages"]] == ["pass", "pass"]

    assert "Nessun caso" in _context(emit("UserPromptSubmit", prompt="/fsr-learn-manual"))
    emit("UserPromptSubmit", prompt=PROMPT, prompt_id="manual")
    emit("Stop")
    source = home / "sources" / "claude" / "wiki-skill" / "SKILL.md"
    source.write_text("Updated source", encoding="utf-8")
    assert "2/3 schede valide" in _context(emit("UserPromptSubmit", prompt="/fsr-learn-manual"))
    manual = {"agent_type": "fsr-manual-learning-routine", "agent_id": "manual-distiller"}
    pending = json.loads(_context(emit("SubagentStart", **manual)).split("\n", 1)[1])
    assert [item["id"] for item in pending["sources"]] == ["wiki-skill"]

    assert emit("Stop")["decision"] == "block"
    manual_report = json.dumps(report(pending))
    emit("PostToolUse", **manual, tool_name="SubagentHandback", tool_input={"message": manual_report})
    manual_review = {"agent_type": "fsr-manual-learning-routine", "agent_id": "manual-reviewer"}
    dossier = json.loads(_context(emit("SubagentStart", **manual_review)).split("\n", 1)[1])
    assert dossier["case_id"] == "wiki/manual"
    assert dossier["distilled_cards"]
    emit("SubagentStop", **manual_review, last_assistant_message=json.dumps({
        "case_id": "wiki/manual", "intent": "review", "evidence": "manifest",
        "question": "Quali risorse servivano?",
        "items": [
            {"name": item["name"], "kind": item["kind"], "considerations": "review candidate"}
            for item in dossier["candidates"]
        ],
    }))
    assert "FSR DECIDE" in emit("Stop")["systemMessage"]


def test_distillation_batches_fit_the_hook_budget_and_resume(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    catalog = {f"long-{i}": "skill" for i in range(9)}
    _registry(home, catalog)
    with sqlite3.connect(home / "index" / "claude" / "registry.sqlite3") as db:
        db.execute("UPDATE capabilities SET status='disabled' WHERE name GLOB 'filler[0-9]*'")
    for name in catalog:
        _skill(home, name, '"A defined workflow"\n' * 500)

    def emit(event, **fields):
        return _run(home, {"session_id": "large", "cwd": str(project), "hook_event_name": event, **fields})

    identity = {"agent_type": "fsr-learning-routine", "agent_id": "worker"}
    emit("UserPromptSubmit", prompt="/fsr-learn-auto")
    context = _context(emit("SubagentStart", **identity))
    first = json.loads(context.split("\n", 1)[1])
    assert len(context) < 10000
    assert 0 < len(first["sources"]) < len(catalog)
    assert all(item["truncated"] for item in first["sources"])
    emit("UserPromptSubmit", prompt="/fsr-learn-auto")
    resumed = json.loads(_context(emit("SubagentStart", **identity)).split("\n", 1)[1])
    assert resumed == first


def test_manual_review_reopens_only_uncertain_automatic_cases_in_this_chat(tmp_path):
    _registry(tmp_path, {})

    def emit(event, **fields):
        return _run(tmp_path, {"hook_event_name": event, "session_id": "chat", **fields})

    emit("UserPromptSubmit", prompt="Ciao")
    emit("Stop")
    file = tmp_path / "learning" / "reviews.sqlite3"
    fixtures = [
        ("decision", "chat", "llm", {"decision": "uncertain", "items": []}),
        ("intent", "chat", "llm", {"decision": "abstain", "tool_intent": "uncertain", "items": []}),
        ("candidate", "chat", "llm", {"decision": "abstain", "items": [{"label": "uncertain"}]}),
        ("resolved", "chat", "llm", {"decision": "abstain", "items": []}),
        ("human", "chat", "user", {"decision": "uncertain", "items": []}),
        ("other", "other", "llm", {"decision": "uncertain", "items": []}),
    ]
    with sqlite3.connect(file) as db:
        db.execute("DELETE FROM cases")
        db.executemany(
            """INSERT INTO cases(id, session, mode, state, dossier, reviewer, verdict, source)
            VALUES (?, ?, 'auto', 'done', ?, 'old-reviewer', ?, ?)""",
            [
                (id, session, json.dumps({"case_id": id, "prompt": "Ciao", "candidates": []}),
                 json.dumps(verdict), source)
                for id, session, source, verdict in fixtures
            ],
        )

    assert "Nessun caso" in _context(emit("UserPromptSubmit", prompt="/fsr-learn-auto"))
    assert "fsr-manual-learning-routine" in _context(emit("UserPromptSubmit", prompt="/fsr-learn-manual"))
    with sqlite3.connect(file) as db:
        assert db.execute("SELECT id, mode, reviewer FROM cases WHERE state='queued' ORDER BY id").fetchall() == [
            ("candidate", "manual", None), ("decision", "manual", None), ("intent", "manual", None)
        ]

    identity = {"agent_type": "fsr-manual-learning-routine", "agent_id": "reviewer"}
    assert "decision" in _context(emit("SubagentStart", **identity))
    emit("SubagentStop", **identity, last_assistant_message=json.dumps({
        "case_id": "decision", "intent": "saluto", "evidence": "Ciao", "question": "Confermi?", "items": [],
    }))
    emit("UserPromptSubmit", prompt="FSR DECIDE " + json.dumps({
        "case_id": "decision", "intent": "saluto", "evidence": "Ciao", "rationale": "È un saluto.",
        "decision": "abstain", "tool_intent": "unneeded", "expected": [], "items": [],
    }))
    with sqlite3.connect(file) as db:
        assert db.execute("SELECT state, source FROM cases WHERE id='decision'").fetchone() == ("done", "user")
        original = db.execute("SELECT verdict FROM automatic_reviews WHERE case_id='decision'").fetchone()[0]
        assert json.loads(original)["decision"] == "uncertain"
