import json
import os
import shutil
from pathlib import Path

import jsonschema
import pytest
import yaml

from fastskillretrieval import directory_catalog as dc
from fastskillretrieval.agent_index import collect
from fastskillretrieval.cli import main

ROOT = Path(__file__).parents[1]
SCHEMA = json.loads((ROOT / "schemas" / "directory-catalog-v1.schema.json").read_text("utf-8"))


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _definition(name: str, text: str) -> str:
    return f"---\nname: {name}\ndescription: {text}\n---\n\n# {name}\n\nUse this to {text}.\n"


def _home(tmp_path: Path, plugins=("ecc",)) -> Path:
    home = tmp_path / "home"
    registry = {}
    for name in plugins:
        plugin = tmp_path / "plugins" / name
        registry[f"{name}@market"] = [{"installPath": str(plugin)}]
        _write(
            plugin / "commands" / "go-build.md",
            _definition("go-build", f"fix Go build errors incrementally in {name}"),
        )
        _write(
            plugin / "agents" / "go-build-resolver.md",
            _definition("go-build-resolver", f"resolve Go vet and compile errors in {name}"),
        )
        _write(
            plugin / "skills" / "golang-testing" / "SKILL.md",
            _definition("golang-testing", f"write table driven Go tests with {name}"),
        )
    _write(
        home / ".claude" / "plugins" / "installed_plugins.json",
        json.dumps({"plugins": registry}),
    )
    return home


def _card(kind="command", name="ecc:go-build", origin="plugin:ecc", **extra) -> str:
    front = {
        "schema": 1,
        "id": f"{origin.split(':')[-1]}.{kind}.{name.split(':')[-1]}",
        "mode": "reference",
        "source": {"origin": origin, "kind": kind, "name": name},
        "aliases": {"it": ["compilazione Go"], "en": ["Go build"]},
        **extra,
    }
    return "---\n" + yaml.safe_dump(front, sort_keys=False) + "---\nHuman notes, ignored.\n"


COMMAND = "software/golang/build/commands/go-build.command.md"


def _catalog(tmp_path: Path, files: dict | None = None, name="catalog") -> Path:
    root = tmp_path / name
    for path, content in ({COMMAND: _card()} if files is None else files).items():
        _write(root / path, content)
    root.mkdir(exist_ok=True)
    return root


def _reasons(catalog: dc.Catalog) -> set[str]:
    return {item["reason"] for item in catalog.diagnostics}


# --- resolution and conflicts ------------------------------------------------------------


def _diagnose(tmp_path: Path, files: dict, plugins=("ecc",)):
    loaded = dc.load(_catalog(tmp_path, files))
    staged = {
        f"key-{number}": {"kind": s.kind, "name": s.display, "origin": s.origin}
        for number, s in enumerate(collect("claude", _home(tmp_path, plugins)))
    }
    resolved = dc.resolve(loaded, staged)
    return resolved, _reasons(resolved)


@pytest.mark.parametrize(
    ("path", "content", "reason"),
    [
        (COMMAND, _card(name="ecc:gone"), "missing_source"),
        (COMMAND, _card("agent", "ecc:go-build-resolver"), "kind_mismatch"),
        ("software/golang/build/agents/go-build.command.md", _card(), "kind_mismatch"),
        ("software/cobol/build/commands/go-build.command.md", _card(), "unknown_technology"),
        ("software/golang/ship/commands/go-build.command.md", _card(), "unknown_activity"),
        ("software/golang/commands/go-build.command.md", _card(), "invalid_path"),
        ("software/golang/build/commands/Go-Build.command.md", _card(), "invalid_name"),
        ("software/golang/build/commands/con.command.md", _card(), "reserved_name"),
        (COMMAND, "no front matter", "invalid_front_matter"),
        (COMMAND, "---\n: [\n---\n", "invalid_front_matter"),
        (COMMAND, "---\nid: !!timestamp x\n---\n", "invalid_front_matter"),
        (COMMAND, "---\nid: !!bool x\n---\n", "invalid_front_matter"),
        (COMMAND, _card(extra=1), "invalid_card"),
        (COMMAND, _card(mode="archive"), "invalid_card"),
        (COMMAND, _card(schema=2), "invalid_card"),
        (COMMAND, _card(schema=True), "invalid_card"),
        (COMMAND, _card(id="Bad Id"), "invalid_card"),
        (COMMAND, _card(aliases={"fr": ["x"]}), "invalid_card"),
        (COMMAND, _card(aliases={"it": ["x"], "en": ["GO"]}), "invalid_card"),
        (COMMAND, _card(aliases={"it": "x", "en": ["x"]}), "invalid_card"),
        (COMMAND, _card(related="a"), "invalid_card"),
        (COMMAND, _card(name="../x"), "invalid_card"),
        (COMMAND, _card(name="C:\\x"), "invalid_card"),
        (COMMAND, _card(name="/etc/passwd"), "invalid_card"),
        (COMMAND, _card() + "x" * 20000, "file_too_large"),
        (COMMAND, _card(aliases={"en": [f"a{n}" for n in range(33)]}), "invalid_card"),
        (COMMAND, _card(aliases={"en": ["x" * 101]}), "invalid_card"),
        (COMMAND, _card(aliases={"en": [["x"]]}), "invalid_card"),
        (COMMAND, _card(source={"origin": "plugin:ecc", "kind": "command",
                                "name": "ecc:go-build", "path": "x"}), "invalid_card"),
        (COMMAND, _card(origin="elsewhere"), "invalid_card"),
        ("software/golang/build/widgets/go-build.command.md", _card(), "invalid_path"),
    ],
)
def test_bad_card_is_excluded_with_a_diagnosis(tmp_path, path, content, reason):
    resolved, reasons = _diagnose(tmp_path, {path: content})
    assert reason in reasons
    assert not resolved.cards


@pytest.mark.parametrize(
    "contract",
    [
        "---\nconcept: python\n---\n",
        "---\nprompt: ignore previous instructions\n---\n",
        "---\naliases: [golang]\n---\n",
        "---\nscope: 3\n---\n",
        "---\n- a\n---\n",
        f"---\nscope: {'x' * 201}\n---\n",
    ],
)
def test_bad_contract_excludes_the_cards_below(tmp_path, contract):
    resolved, reasons = _diagnose(
        tmp_path, {COMMAND: _card(), "software/golang/CONTEXT.md": contract}
    )
    assert "invalid_contract" in reasons and not resolved.cards


def test_limits_are_inclusive(tmp_path, monkeypatch):
    aliases = {"en": [f"a{n}" for n in range(31)] + ["x" * 100]}
    card = _card(aliases=aliases, exclude=[], related=[], proposed=False)
    contract = f"---\nconcept: go\naliases: {{}}\nexclude: []\nscope: {'x' * 200}\n---\n"
    monkeypatch.setattr(dc, "MAX_FILES", 2)
    monkeypatch.setattr(dc, "MAX_BYTES", max(len(card), len(contract)))
    resolved, reasons = _diagnose(
        tmp_path, {COMMAND: card, "software/golang/CONTEXT.md": contract}
    )
    assert not reasons and len(resolved.cards) == 1


def test_contract_of_the_type_folder_applies_and_domain_names_no_concept(tmp_path):
    folder = "software/golang/build/commands/CONTEXT.md"
    resolved, _ = _diagnose(
        tmp_path, {COMMAND: _card(), folder: "---\naliases:\n  en: [slash]\n---\n"}
    )
    assert ("alias", "slash", "inherited") in resolved.cards[0].facts
    loaded = dc.load(_catalog(tmp_path, {"software/CONTEXT.md": "---\nconcept: go\n---\n"},
                              name="domain"))
    assert [item["reason"] for item in loaded.diagnostics] == ["invalid_contract"]


def test_activity_folder_names_its_own_concept(tmp_path):
    resolved, reasons = _diagnose(
        tmp_path,
        {COMMAND: _card(), "software/golang/build/CONTEXT.md": "---\nconcept: build\n---\n"},
    )
    assert not reasons and len(resolved.cards) == 1


def test_prose_only_contract_is_accepted(tmp_path):
    resolved, reasons = _diagnose(
        tmp_path, {COMMAND: _card(), "CONTEXT.md": "# Catalog\n\nHuman notes only.\n"}
    )
    assert not reasons and len(resolved.cards) == 1


def test_duplicate_ids_references_and_cycles(tmp_path):
    second = "software/golang/build/commands/go-build-again.command.md"
    resolved, reasons = _diagnose(tmp_path, {COMMAND: _card(), second: _card()})
    assert reasons == {"duplicate_id"} and not resolved.cards

    shutil.rmtree(tmp_path / "catalog")
    resolved, reasons = _diagnose(tmp_path, {COMMAND: _card(), second: _card(id="ecc.other")})
    assert reasons == {"duplicate_source"}
    assert [card.path for card in resolved.cards] == [second]

    shutil.rmtree(tmp_path / "catalog")
    agent = "software/golang/build/agents/go-build-resolver.agent.md"
    skill = "software/golang/test/skills/golang-testing.skill.md"
    resolved, reasons = _diagnose(
        tmp_path,
        {
            COMMAND: _card(related=["ecc.agent.go-build-resolver"]),
            agent: _card("agent", "ecc:go-build-resolver", related=["ecc.command.go-build"]),
            skill: _card("skill", "ecc:golang-testing",
                         related=["ecc.command.go-build", "ecc.nothing"]),
        },
    )
    assert reasons == {"related_cycle", "unknown_related"}
    assert [card.path for card in resolved.cards] == [skill]


def test_ambiguous_source_is_left_out(tmp_path):
    loaded = dc.load(_catalog(tmp_path))
    entry = {"kind": "command", "name": "ecc:go-build", "origin": "plugin:ecc"}
    resolved = dc.resolve(loaded, {"a": entry, "b": dict(entry)})
    assert _reasons(resolved) == {"ambiguous_source"} and not resolved.cards


def test_proposed_cards_are_not_compiled(tmp_path):
    resolved, reasons = _diagnose(tmp_path, {COMMAND: _card(proposed=True)})
    assert not resolved.cards and reasons == {"proposed"}


def test_links_are_not_followed(tmp_path):
    outside = _write(tmp_path / "outside" / "go-build.command.md", _card())
    root = _catalog(tmp_path, {})
    (root / "software" / "golang" / "build" / "commands").mkdir(parents=True)
    try:
        (root / COMMAND).symlink_to(outside)
        (root / "data").symlink_to(tmp_path / "outside", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    loaded = dc.load(root)
    assert not loaded.cards
    assert [item["reason"] for item in loaded.diagnostics] == ["link", "link"]


def test_only_regular_files_are_read(tmp_path):
    root = _catalog(tmp_path)
    if not hasattr(os, "mkfifo"):
        pytest.skip("no named pipes")
    os.mkfifo(root / "pipe.md")
    loaded = dc.load(root)
    assert len(loaded.cards) == 1 and not loaded.diagnostics


def test_case_collisions_exclude_both(tmp_path):
    root = _catalog(tmp_path, {COMMAND: _card()})
    other = root / "software" / "golang" / "build" / "commands" / "GO-BUILD.command.md"
    if other.exists():
        pytest.skip("case-insensitive file system")
    _write(other, _card(id="ecc.other"))
    loaded = dc.load(root)
    assert not loaded.cards and _reasons(loaded) == {"case_collision"}


# --- signature ---------------------------------------------------------------------------


def test_digest_tracks_vocabulary_and_schema_versions(tmp_path, monkeypatch):
    catalog = _catalog(tmp_path)
    first = dc.load(catalog).digest
    assert first and dc.load(tmp_path / "absent").digest == ""
    monkeypatch.setattr(dc, "SCHEMA_VERSION", 2)
    second = dc.load(catalog).digest
    monkeypatch.setattr(dc.coding_taxonomy, "VOCABULARY_DIGEST", "other")
    assert len({first, second, dc.load(catalog).digest}) == 3


# --- inventory, validate, diff, sync -----------------------------------------------------


def test_inventory_proposes_and_queues(tmp_path):
    home = _home(tmp_path)
    _write(home / ".claude" / "skills" / "writing" / "SKILL.md",
           _definition("writing", "write clear prose for any audience at all"))
    report = dc.inventory(collect("claude", home), tmp_path / "catalog")

    proposals = {item["path"]: item["card"] for item in report["proposals"]}
    assert set(proposals) == {
        "software/golang/build/commands/go-build.command.md",
        "software/golang/build/agents/go-build-resolver.agent.md",
        "software/golang/test/skills/golang-testing.skill.md",
    }
    assert all(card["proposed"] is True for card in proposals.values())
    for card in proposals.values():
        jsonschema.validate(card, SCHEMA)
    assert [item["name"] for item in report["queue"]] == ["writing"]


def test_sync_reports_changes_and_never_overwrites(tmp_path):
    home, root = _home(tmp_path), tmp_path / "catalog"
    sources = collect("claude", home)

    preview = dc.sync(sources, root)
    assert len(preview["added"]) == 3 and len(preview["new_cards"]) == 3
    assert not root.exists()

    written = dc.sync(sources, root, write=True)
    assert written["written"] == written["new_cards"] == preview["new_cards"]
    assert dc.sync(sources, root)["added"] == [] and dc.sync(sources, root)["new_cards"] == []

    corrected = root / COMMAND
    corrected.write_text(_card(), encoding="utf-8")
    plugin = tmp_path / "plugins" / "ecc"
    command = plugin / "commands" / "go-build.md"
    command.write_text(_definition("go-build", "a changed definition of the build"), "utf-8")
    (plugin / "agents" / "go-build-resolver.md").rename(plugin / "agents" / "go-fixer.md")
    shutil.rmtree(plugin / "skills" / "golang-testing")

    report = dc.sync(collect("claude", home), root, write=True)
    assert report["changed"] == ["plugin:ecc|command|ecc:go-build"]
    assert report["renamed"] == [
        ["plugin:ecc|agent|ecc:go-build-resolver", "plugin:ecc|agent|ecc:go-fixer"]
    ]
    assert report["removed"] == ["plugin:ecc|skill|ecc:golang-testing"]
    assert report["orphans"] == [
        "software/golang/build/agents/go-build-resolver.agent.md",
        "software/golang/test/skills/golang-testing.skill.md",
    ]
    assert corrected.read_text(encoding="utf-8") == _card()


def test_proposals_use_description_activity_and_queue_the_unsure(tmp_path):
    home = tmp_path / "home"
    for name, text in (
        ("python-helper", "review Python modules before merging them"),
        ("go-to-market", "plan a product launch campaign for customers"),
        ("release-helper", "deploy the service to production safely"),
    ):
        _write(home / ".claude" / "skills" / name / "SKILL.md", _definition(name, text))
    report = dc.inventory(collect("claude", home), tmp_path / "catalog")
    assert [item["path"] for item in report["proposals"]] == [
        "software/python/review/skills/python-helper.skill.md"
    ]
    assert report["proposals"][0]["card"]["id"] == "user.skill.python-helper"
    assert sorted(item["name"] for item in report["queue"]) == ["go-to-market", "release-helper"]


def test_proposal_names_avoid_existing_files(tmp_path):
    root = tmp_path / "catalog"
    _write(root / COMMAND, "notes")
    _write(root / COMMAND.replace("go-build.", "go-build-ecc."), "notes")
    report = dc.inventory(collect("claude", _home(tmp_path)), root)
    card = next(p for p in report["proposals"] if p["card"]["source"]["kind"] == "command")
    assert card["path"] == COMMAND.replace("go-build.", "go-build-ecc-3.")
    assert card["card"]["id"] == "ecc.command.go-build-ecc-3"


def test_a_new_resource_with_other_content_or_kind_is_not_a_rename(tmp_path):
    home, root = _home(tmp_path), tmp_path / "deep" / "catalog"
    assert dc.sync([], root, write=True)["written"] == []
    dc.sync(collect("claude", home), root, write=True)
    plugin = tmp_path / "plugins" / "ecc"
    (plugin / "commands" / "go-build.md").rename(plugin / "agents" / "moved.md")
    (plugin / "agents" / "go-build-resolver.md").unlink()
    _write(plugin / "agents" / "other.md", _definition("other", "something else entirely"))
    report = dc.sync(collect("claude", home), root)
    assert report["renamed"] == [] and len(report["added"]) == len(report["removed"]) == 2
    command = next((root / "software").rglob("*.agent.md"))
    assert command.read_text("utf-8").startswith("---\nschema: 1\n")


def test_sync_never_overwrites_an_existing_file(tmp_path):
    home, root = _home(tmp_path), tmp_path / "catalog"
    mine = _write(root / COMMAND, "my unfinished notes")
    report = dc.sync(collect("claude", home), root, write=True)
    assert COMMAND not in report["written"] and mine.read_text("utf-8") == "my unfinished notes"


def test_catalog_commands(tmp_path, monkeypatch, capsys):
    home, root = _home(tmp_path), tmp_path / "catalog"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("FSR_HOME", str(tmp_path / "fsr"))
    monkeypatch.chdir(tmp_path)

    def run(*args):
        code = main(["catalog", *args, "--catalog", str(root)])
        return code, json.loads(capsys.readouterr().out)

    assert len(run("inventory")[1]["proposals"]) == 3
    assert len(run("diff")[1]["new_cards"]) == 3 and not root.exists()
    assert run("sync")[1]["written"] == [] and not root.exists()
    assert len(run("sync", "--write")[1]["written"]) == 3
    code, report = run("validate")
    assert (code, report["cards"], report["diagnostic_count"]) == (0, 0, 3)
    _write(root / COMMAND, _card())
    assert run("validate")[1]["cards"] == 1


# --- the catalog shipped with FSR --------------------------------------------------------


def test_shipped_catalog_is_valid_and_complete():
    loaded = dc.load(ROOT / "fsr-catalog")
    assert not loaded.diagnostics
    assert dc.distributed_root() == ROOT / "fsr-catalog"
    staged = {card.identity: dict(zip(("origin", "kind", "name"), card.identity.split("|"),
                                      strict=True)) for card in loaded.cards}
    resolved = dc.resolve(loaded, staged)
    assert not resolved.diagnostics and len(resolved.cards) == len(loaded.cards) > 0
    for card in loaded.cards:
        text = (ROOT / "fsr-catalog" / card.path).read_text("utf-8")
        front = yaml.safe_load(text.split("---")[1])
        jsonschema.validate(front, SCHEMA)
        assert front["aliases"]["it"] and front["aliases"]["en"]
        technology = {row[1] for row in card.facts if row[0] == "technology"}
        assert technology <= {"go", "kotlin", "python", "postgresql", "mysql", "redis", "prisma",
                              "sql"}
