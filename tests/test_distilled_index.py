import hashlib
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from fastskillretrieval import distilled_index
from fastskillretrieval.agent_index import init_index
from fastskillretrieval.cli import main
from fastskillretrieval.distilled_index import build_distilled_index, card_name


@pytest.fixture
def tmp_path(short_path):
    return short_path  # every test here indexes below <project>/.fsr


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path


def definition(path, name, description="Check that the application restores draft settings."):
    body = f"---\nname: {name}\ndescription: {description}\n---\n\nPreserve the draft.\n"
    return write(path, body)


def receipt(project, name, kind, source, cue="Confirm reconciliation of pending drafts."):
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    body = (
        f"# {name}\n\nShort summary.\n\n"
        f"- ID: {name}\n- Tipo: {kind}\n- Origine: test\n"
        f"- Impronta della definizione originale: {source_hash}\n\n"
        f"## Quando usarla\n\n- {cue}\n\n"
        "## Quando evitarla\n\n- ignorethisexclusion\n\n"
        "## Prerequisiti\n\n- ignorethisprerequisite\n\n"
        "## Parole chiave\n\n- draftreconcile\n\n"
        "## Esempi IT\n\n- ignorethisexampleitalian\n\n"
        "## Esempi EN\n\n- ignorethisexampleenglish\n"
    )
    body_hash = hashlib.sha256(body.encode()).hexdigest()
    return write(
        project / ".fsr" / "distilled" / (kind + "s") / card_name(name),
        f"<!-- fsr-card: 1 {source_hash} {body_hash} -->\n{body}",
    )


def rows(index):
    with sqlite3.connect(index / "registry.sqlite3") as db:
        return {
            name: values
            for name, *values in db.execute(
                "SELECT c.name,f.description,f.capabilities,f.use_when,f.aliases,f.technologies "
                "FROM capabilities c JOIN capability_fts f ON c.id=f.capability_id"
            )
        }


def test_distilled_index_validates_receipts_and_leaves_baseline_untouched(tmp_path):
    project, home, global_fsr = tmp_path / "project", tmp_path / "home", tmp_path / "global-fsr"
    env = {"FSR_HOME": str(global_fsr)}
    (project / ".git").mkdir(parents=True)
    nested = project / "nested"
    nested.mkdir()
    skills = project / ".claude" / "skills"
    good = definition(skills / "draft" / "SKILL.md", "draft")
    agent = definition(home / ".claude" / "agents" / "draft-review.md", "draft-review")
    command = definition(project / ".claude" / "commands" / "draft-check.md", "draft-check")
    stale = definition(skills / "stale" / "SKILL.md", "stale")
    tampered = definition(skills / "tampered" / "SKILL.md", "tampered")
    definition(skills / "missing" / "SKILL.md", "missing")
    receipt(project, "draft", "skill", good)
    agent_cue = "Review concurrent restore callbacks in React."
    receipt(project, "agent--draft-review", "agent", agent, agent_cue)
    review = "Review recovery of draft settings and detect duplicate callbacks in regression diffs."
    write(global_fsr / "review" / "claude.json", json.dumps({
        "version": 1,
        "agents": {"agent--draft-review": {
            "description": review, "label": "Draft review",
            "fingerprint": hashlib.sha256(agent.read_bytes()).hexdigest()[:16],
            "keywords": ["draftrestore"],
        }},
    }))
    receipt(project, "cmd--draft-check", "command", command, "unwantedcommandcue")
    receipt(project, "stale", "skill", stale, "unwantedstalecue")
    definition(stale, "stale", "Check background rendering of unsaved drafts.")
    card = receipt(project, "tampered", "skill", tampered, "unwantedtamperedcue")
    write(card, card.read_text(encoding="utf-8").replace("tamperedcue", "modifiedcue"))

    baseline = init_index("claude", home=home, project=project, env=env)
    baseline_dir = global_fsr / "index" / "claude"
    base_rows = rows(baseline_dir)
    baseline_data = (baseline_dir / "registry.sqlite3").read_bytes()
    source_original = good.read_bytes()

    result = build_distilled_index(nested, home=home, env=env)
    assert result["distilled"] == {
        "applied": 2, "missing": 1, "invalid": 1, "stale": 1, "commands_ignored": 1,
    }
    assert baseline["published"] == result["published"] == 6
    root = project / ".fsr" / "experimental-index"
    pointer = json.loads((root / "current.json").read_text())
    assert pointer == {"version": 1, "generation": result["generation"]}
    generation = root / "g" / pointer["generation"]
    copied_source = generation / "sources" / "claude" / "draft" / "SKILL.md"
    assert copied_source.read_bytes() == source_original
    assert (baseline_dir / "registry.sqlite3").read_bytes() == baseline_data
    assert good.read_bytes() == source_original
    experiment = rows(generation / "index" / "claude")
    assert set(experiment) == set(base_rows)
    for name in experiment:
        if name not in ("draft", "agent--draft-review"):
            assert experiment[name] == base_rows[name]
        else:
            assert experiment[name][:2] == base_rows[name][:2]
            assert experiment[name][4] == base_rows[name][4]
            assert experiment[name][3].endswith("draftreconcile")
    assert experiment["draft"][2].endswith("Confirm reconciliation of pending drafts.")
    assert experiment["agent--draft-review"][2].endswith(agent_cue)
    assert "duplicate callbacks" in experiment["agent--draft-review"][0]
    assert "draftrestore" in experiment["agent--draft-review"][3]
    assert "ignorethis" not in repr(experiment)
    with sqlite3.connect(generation / "index" / "claude" / "registry.sqlite3") as db:
        assert db.execute("SELECT name, facet, concept FROM fsr_coding_facets "
                          "WHERE evidence='distilled'").fetchall() == [
            ("agent--draft-review", "technology", "react")
        ]

    again = build_distilled_index(project, home=home, env=env, if_stale=True)
    assert again["status"] == "current" and again["generation"] == pointer["generation"]
    receipt(project, "draft", "skill", good, "Check restored drafts after starting a new session.")
    changed = build_distilled_index(project, home=home, env=env, if_stale=True)
    assert changed["rebuilt"] and changed["generation"] != result["generation"]
    assert changed["signature"] != result["signature"]
    assert rows(generation / "index" / "claude") == experiment


def test_distilled_index_refuses_symlink_root_and_card(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    alternate = tmp_path / "outside"
    alternate.mkdir()
    link = project / ".fsr"
    try:
        link.symlink_to(alternate, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation unavailable")
    with pytest.raises(ValueError, match="Unsafe experimental index"):
        build_distilled_index(project, home=tmp_path)
    assert not list(alternate.iterdir())
    link.unlink()
    source = definition(project / ".claude" / "skills" / "draft" / "SKILL.md", "draft")
    target = receipt(alternate, "draft", "skill", source)
    card = link / "distilled" / "skills" / card_name("draft")
    card.parent.mkdir(parents=True)
    card.symlink_to(target)
    result = build_distilled_index(project, home=tmp_path)
    assert result["distilled"]["invalid"] == 1
    assert result["distilled"]["applied"] == 0


def test_compound_generation_copies_model_appends_cues_and_rolls_back(tmp_path, monkeypatch):
    compound = pytest.importorskip("fastskillretrieval.compound")
    np = pytest.importorskip("numpy")
    project, model = tmp_path / "project", tmp_path / "e5"
    source = definition(project / ".claude" / "skills" / "draft" / "SKILL.md", "draft")
    receipt(project, "draft", "skill", source)
    write(model / "model.onnx", "fake model")
    write(model / "tokenizer.json", "{}")
    passages = []

    class StubModel:
        def __init__(self, path):
            assert path != model

        def embed(self, texts):
            passages.extend(texts)
            return np.ones((len(texts), 2), dtype="float32")

    monkeypatch.setattr(compound, "Model", StubModel)
    env = {"FSR_HOME": str(tmp_path / "baseline")}
    first = build_distilled_index(project, home=tmp_path, env=env, model=model)
    assert "Confirm reconciliation of pending drafts." in passages[0]
    assert "Keywords: draftreconcile." in passages[0]
    root = project / ".fsr" / "experimental-index"
    generation = root / "g" / first["generation"]
    index = generation / "index" / "claude"
    with sqlite3.connect(index / "compound.sqlite3") as db:
        intent, aliases = db.execute("SELECT intent,aliases FROM idx WHERE name='draft'").fetchone()
        assert "Confirm reconciliation of pending drafts." in intent
        assert aliases.endswith("draftreconcile")
    assert compound.Router(index).names == ["draft"]
    same = build_distilled_index(project, home=tmp_path, env=env, model=model, if_stale=True)
    assert same["status"] == "current"

    write(model / "model.onnx", "changed model")
    second = build_distilled_index(project, home=tmp_path, env=env, model=model, if_stale=True)
    assert second["generation"] != first["generation"]
    assert (generation / "model" / "model.onnx").read_text() == "fake model"

    def broken(*_):
        raise RuntimeError("model load failed")

    monkeypatch.setattr(compound, "build", broken)
    with pytest.raises(RuntimeError, match="model load failed"):
        build_distilled_index(project, home=tmp_path, env=env, model=model)
    assert len(list((root / "g").iterdir())) == 2
    assert json.loads((root / "current.json").read_text())["generation"] == second["generation"]


def test_distilled_cli_builds_only_local_generation(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    definition(project / ".claude" / "skills" / "draft" / "SKILL.md", "draft")
    global_fsr = tmp_path / "global"
    monkeypatch.setenv("FSR_HOME", str(global_fsr))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert main(["init-index", "--agent", "claude", "--project", str(project), "--distilled"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["distilled"]["missing"] == 1
    assert output["compound"] is False
    assert not global_fsr.exists()
    assert (project / ".fsr" / "experimental-index" / "current.json").is_file()


def test_a_generation_published_by_0_4_2_is_still_current(tmp_path):
    project = tmp_path / "project"
    definition(project / ".claude" / "skills" / "draft" / "SKILL.md", "draft")
    built = build_distilled_index(project, home=tmp_path)
    root, old = project / ".fsr" / "experimental-index", "a" * 32
    (root / "generations").mkdir()
    (root / "g" / built["generation"]).rename(root / "generations" / old)
    write(root / "current.json", json.dumps({"version": 1, "generation": old}))

    again = build_distilled_index(project, home=tmp_path, if_stale=True)

    assert again["status"] == "current"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for the hook")
@pytest.mark.parametrize(
    ("folder", "name", "version", "profile"),
    [
        ("g", "a" * 12, 1, "distilled"),
        ("generations", "a" * 32, 1, "distilled"),  # published by 0.4.2
        ("g", "a" * 12, 2, "base"),
        ("generations", "a" * 16, 1, "base"),
        ("generations", None, 1, "base"),
    ],
)
def test_hook_accepts_only_known_distilled_pointers(tmp_path, folder, name, version, profile):
    project = tmp_path / "project"
    definition(project / ".claude" / "skills" / "draft" / "SKILL.md", "draft")
    built = build_distilled_index(project, home=tmp_path)
    root = project / ".fsr" / "experimental-index"
    active = root / folder / str(name)
    active.parent.mkdir(exist_ok=True)
    (root / "g" / built["generation"]).rename(active)
    summary = active / "index" / "claude" / "index.json"
    write(summary, json.dumps({**json.loads(summary.read_text("utf-8")), "generation": name}))
    write(root / "current.json", json.dumps({"version": version, "generation": name}))
    script = (
        "const {resolveIndexProfile} = require(process.argv[1]);"
        "process.stdout.write(resolveIndexProfile('base', 'claude', {cwd: process.argv[2]},"
        " {FSR_DISTILLED_INDEX: '1'}).profile);"
    )
    resolver = Path(distilled_index.__file__).parent / "assets" / "fsr-index-profile.cjs"

    out = subprocess.run(
        ["node", "-e", script, str(resolver), str(project)],
        capture_output=True, text=True, check=True,
    ).stdout

    assert out == profile
