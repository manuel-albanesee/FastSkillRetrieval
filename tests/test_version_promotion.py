"""Version changes: the automatic patch bump of version.yml and the explicit promotion."""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "bump_patch_version.py"
FILES = ("pyproject.toml", "uv.lock", "src/fastskillretrieval/__init__.py")
_spec = importlib.util.spec_from_file_location("bump_patch_version", SCRIPT)
bump = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bump)


def _project(root: Path) -> str:
    """The three versioned files of this repository, copied, plus the script."""
    for name in (*FILES, "scripts/bump_patch_version.py"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, root / name)
    return _version(root)


def _version(root: Path) -> str:
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'^version = "([^"]+)"', text, re.MULTILINE).group(1)


def _texts(root: Path) -> list[str]:
    return [(root / name).read_text(encoding="utf-8") for name in FILES]


def test_set_updates_the_three_files_and_nothing_else(tmp_path, monkeypatch, capsys):
    current = _project(tmp_path)
    before = _texts(tmp_path)
    monkeypatch.chdir(tmp_path)

    bump.main(["--set", "9.0.0"])

    assert capsys.readouterr().out.strip() == "9.0.0"
    for old, new in zip(before, _texts(tmp_path), strict=True):
        assert new == old.replace(f'"{current}"', '"9.0.0"', 1) and new != old


@pytest.mark.parametrize("target", [
    "CURRENT", "0.0.9", "1.0", "1.0.0rc1", "v9.0.0", "09.0.0", "9.0.0.1", "",
])
def test_set_refuses_anything_but_a_later_triplet(tmp_path, monkeypatch, target):
    current = _project(tmp_path)
    before = _texts(tmp_path)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as error:
        bump.main(["--set", current if target == "CURRENT" else target])

    assert error.value.code
    assert _texts(tmp_path) == before


def test_set_writes_nothing_when_the_files_disagree(tmp_path, monkeypatch):
    current = _project(tmp_path)
    init = tmp_path / FILES[2]
    init.write_text(init.read_text("utf-8").replace(current, "0.0.1"), "utf-8")
    before = _texts(tmp_path)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit, match="Inconsistent"):
        bump.main(["--set", "9.0.0"])

    assert _texts(tmp_path) == before


def test_set_and_push_range_cannot_be_combined(capsys):
    with pytest.raises(SystemExit) as error:
        bump.main(["--set", "9.0.0", "--push-range", "a", "b"])
    assert error.value.code == 2


def _bash() -> str:
    if os.name != "nt":
        return "bash"
    return str(Path(shutil.which("git")).parents[1] / "bin" / "bash.exe")  # not the WSL one


class Repository:
    """A bare `main`, a working clone and the real shell step of version.yml."""

    def __init__(self, root: Path):
        self.origin, self.work, self.runner = root / "origin.git", root / "work", root / "runner"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        self._clone(self.work)
        self.start = _project(self.work)
        self.push("initial")
        self._clone(self.runner)
        workflow = yaml.safe_load(
            (ROOT / ".github" / "workflows" / "version.yml").read_text(encoding="utf-8"))
        self.step = workflow["jobs"]["bump"]["steps"][-1]["run"]

    def _clone(self, target: Path) -> None:
        # Set by the clone itself: its checkout must not follow a global core.autocrlf=true
        # (the default of Git for Windows), or the files look modified once it is turned off.
        subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=false", self.origin, target],
                       check=True, capture_output=True)
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid")):
            self.git(target, "config", key, value)

    def git(self, where: Path, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=where, check=True, capture_output=True, text=True, encoding="utf-8"
        ).stdout.strip()

    def head(self) -> str:
        return self.git(self.origin, "rev-parse", "main")

    def commit(self, message: str) -> None:
        (self.work / f"{message}.txt").write_text(message, encoding="utf-8")
        self.git(self.work, "add", "-A")
        self.git(self.work, "commit", "-qm", message)

    def send(self) -> tuple[str, str]:
        """Push the local commits; returns (before, after) as the push event reports them."""
        self.git(self.work, "fetch", "-q")
        heads = self.git(self.work, "ls-remote", "origin", "refs/heads/main")
        before = heads.split()[0] if heads else "0" * 40
        self.git(self.work, "push", "-q", "origin", "HEAD:main")
        return before, self.git(self.work, "rev-parse", "HEAD")

    def push(self, *messages: str) -> tuple[str, str]:
        if "origin/main" in self.git(self.work, "branch", "-r"):
            self.git(self.work, "pull", "-q", "--rebase")
        for message in messages:
            self.commit(message)
        return self.send()

    def promote(self, version: str) -> None:
        self.git(self.work, "pull", "-q", "--rebase")
        subprocess.run([sys.executable, "scripts/bump_patch_version.py", "--set", version],
                       cwd=self.work, check=True, capture_output=True)
        self.git(self.work, "commit", "-qam", f"release: {version}")

    def run_workflow(self, push: tuple[str, str], run_id: int) -> str:
        env = {**os.environ, "PUSH_BEFORE": push[0], "GITHUB_SHA": push[1],
               "GITHUB_RUN_ID": str(run_id),
               "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]])}
        self.git(self.runner, "fetch", "-q")
        subprocess.run([_bash(), "-e", "-o", "pipefail", "-c", self.step], cwd=self.runner,
                       env=env, check=True, capture_output=True)
        self.git(self.runner, "fetch", "-q")
        return self.git(self.runner, "show", "origin/main:pyproject.toml")

    def main_version(self) -> str:
        text = self.git(self.origin, "show", "main:pyproject.toml")
        return re.search(r'^version = "([^"]+)"', text, re.MULTILINE).group(1)


def _next(version: str) -> str:
    major, minor, patch = map(int, version.split("."))
    return f"{major}.{minor}.{patch + 1}"


def test_ordinary_push_is_bumped_once(short_path):
    repository = Repository(short_path)
    push = repository.push("feature")

    repository.run_workflow(push, 1)
    bumped = repository.head()
    repository.run_workflow(push, 1)  # a re-run of the same run

    assert repository.head() == bumped
    assert repository.main_version() == _next(repository.start)


def test_the_temporary_clones_ignore_a_global_autocrlf(short_path, monkeypatch):
    config = short_path / "gitconfig"
    config.write_text("[core]\n\tautocrlf = true\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    repository = Repository(short_path)
    repository.promote("9.0.0")

    repository.run_workflow(repository.send(), 1)

    assert repository.main_version() == "9.0.0"


@pytest.mark.parametrize("after", [(), ("notes",)], ids=["promotion", "promotion-then-commit"])
def test_push_holding_a_promotion_is_not_bumped_again(short_path, after):
    repository = Repository(short_path)
    repository.promote("9.0.0")
    for message in after:
        repository.commit(message)
    push = repository.send()

    repository.run_workflow(push, 1)

    assert repository.head() == push[1]
    assert repository.main_version() == "9.0.0"
    repository.run_workflow(repository.push("fix"), 2)  # the automatic rule resumes
    assert repository.main_version() == "9.0.1"


def test_run_queued_before_a_promotion_still_bumps_on_top_of_it(short_path):
    """The limit of the existing check: the earlier push has no promotion in its own range.

    The promoted commit keeps its version and SHA; docs/icm/release/promozione.md therefore asks
    to promote only when no version run is pending.
    """
    repository = Repository(short_path)
    earlier = repository.push("feature")
    repository.promote("9.0.0")
    promotion = repository.send()

    repository.run_workflow(earlier, 1)

    assert repository.main_version() == "9.0.1"
    assert '"9.0.0"' in repository.git(repository.origin, "show", f"{promotion[1]}:pyproject.toml")
