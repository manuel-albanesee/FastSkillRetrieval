"""Observable limits of indexing: staged folder names, durability and card history."""

import json
import os
import stat
import threading

from test_learning_control import FOLDER, NEW, _cli, _propose, _report, _setup

from fastskillretrieval import (
    agent_index,
    agent_review,
    coding_taxonomy,
    distilled_index,
    index_generations,
)
from fastskillretrieval.agent_index import init_index


def test_sources_of_the_same_name_are_numbered_from_two(tmp_path):
    sources = []
    for number in range(4):
        folder = tmp_path / str(number)
        folder.mkdir()
        (folder / "SKILL.md").write_text("---\nname: probe\ndescription: d\n---\n")
        sources.append(agent_index.Source("skill", "probe", "user", folder))
    staged = {}
    # a counter that does not advance loops for ever: fail instead of hanging
    worker = threading.Thread(
        target=lambda: staged.update(agent_index.stage(sources, tmp_path / "staged")), daemon=True
    )
    worker.start()
    worker.join(30)
    assert not worker.is_alive()
    assert list(staged) == ["probe", "probe--user", "probe--2", "probe--3"]


def test_a_new_coding_vocabulary_makes_the_distilled_index_stale(tmp_path, monkeypatch):
    # without a folder catalog, whose own digest would also carry the vocabulary
    env = {"FSR_CATALOG_DIR": str(tmp_path / "no-catalog")}

    def signature():
        return distilled_index.input_signature(
            tmp_path, tmp_path, tmp_path / "cards", tmp_path / "review.json", None, env=env
        )

    before = signature()
    assert signature() == before
    monkeypatch.setattr(coding_taxonomy, "VOCABULARY_DIGEST", "0" * 64)
    assert signature() != before


def test_a_generation_with_read_only_files_can_be_put_on_disk(tmp_path, monkeypatch):
    generation = tmp_path / "generation"
    generation.mkdir()
    (generation / "definition.md").write_text("d")
    (generation / "definition.md").chmod(0o444)
    real = os.open

    def as_ordinary_user(path, flags, *args, **kwargs):
        # root may open anything for writing: refuse as the kernel does for everybody else
        if flags & os.O_RDWR and not os.stat(path).st_mode & stat.S_IWUSR and os.name != "nt":
            raise PermissionError(path)
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", as_ordinary_user)
    index_generations.sync(generation)


def test_the_proposal_history_stays_readable_text(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    assert _propose(capsys, NEW + " Città e perché.")[0] == 0
    stored = (tmp_path / "fsr" / "proposals" / "claude.json").read_text(encoding="utf-8")
    assert "Città e perché." in stored
    assert json.loads(stored)[0]["state"] == "proposed"


def test_undoing_a_card_keeps_an_index_that_already_matches(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    previous = "A first reviewed description of this ingress agent, long enough to be accepted."
    agent_review.apply("claude", FOLDER, previous, "first review", 4, 4)
    init_index("claude", home=tmp_path / "user", project=tmp_path)
    _propose(capsys)
    assert _cli(capsys, "apply", "1", *_report(tmp_path))[0] == 0
    fsr = tmp_path / "fsr"
    assert index_generations.rollback(fsr, "claude")["status"] == "ok"
    active = index_generations.data_home(fsr, "claude")

    assert _cli(capsys, "rollback", "1")[1]["state"] == "rolled_back"
    assert index_generations.data_home(fsr, "claude") == active
