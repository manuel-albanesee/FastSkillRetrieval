"""Behaviour of the latency index builder and of the install smoke check, without network."""

import importlib.util
import json
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_latency_index_is_deterministic_and_publishes_every_resource(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("FSR_CATALOG_DIR", raising=False)
    index = script("latency_index")
    assert index.main(["--out", str(tmp_path / "out"), "--size", "6"]) == 0
    assert "indexed 6 of 6 resources" in capsys.readouterr().out
    user = tmp_path / "out" / "user" / ".claude"
    kinds = {kind: len(list((user / kind).iterdir())) for kind in ("skills", "agents", "commands")}
    assert kinds == {"skills": 4, "agents": 1, "commands": 1}
    index.generate(tmp_path / "again", 6)
    first, second = (
        sorted((p.relative_to(base).as_posix(), p.read_bytes()) for p in base.rglob("*.md"))
        for base in (tmp_path / "out" / "user", tmp_path / "again")
    )
    assert first == second


@pytest.mark.parametrize("size, used", [("0", False), ("6", True)])
def test_latency_index_refuses_a_bad_size_or_a_used_folder(tmp_path, capsys, size, used):
    if used:
        (tmp_path / "kept").write_text("x", encoding="utf-8")
    assert script("latency_index").main(["--out", str(tmp_path), "--size", size]) == 2
    assert "--size must be positive and --out new or empty" in capsys.readouterr().out
    assert not (tmp_path / "user").exists()


class Processes:
    """Stands in for venv and subprocess: the fake install and uninstall edit the settings file."""

    def __init__(self, check, fault=None):
        self.check, self.fault, self.calls = check, fault, []

    def run(self, command, *, cwd, env, **_):
        assert "PYTHONPATH" not in env and command[1] == "-I"
        args = command[2:]
        self.calls.append(args)
        settings = Path(env["HOME"]) / ".claude" / "settings.json"
        output = ""
        if args[0] == "-c":
            base = ROOT if self.fault == "imported_from_source" else Path(cwd) / "venv"
            output = f"{base / 'fastskillretrieval' / '__init__.py'}\n"
        elif args[1] == "fastskillretrieval":
            self.edit(settings, args[2])
        code = 1 if self.fault == "pip_fails" and "pip" in args else 0
        return subprocess.CompletedProcess(command, code, output, "boom" if code else "")

    def edit(self, settings, action):
        config = json.loads(settings.read_text(encoding="utf-8"))
        entries = config["hooks"]["UserPromptSubmit"]
        ours = {"hooks": [{"type": "command", "command": "node fsr-hook.cjs claude"}]}
        foreign = [entry for entry in entries if "fsr-hook" not in json.dumps(entry)]
        if action == "uninstall":
            entries = entries if self.fault == "uninstall_keeps_hook" else foreign
        elif self.fault == "duplicates":
            entries = [*entries, ours]
        elif self.fault == "drops_foreign":
            entries = [ours]
        elif self.fault != "registers_nothing":
            entries = [*foreign, ours]
        config["hooks"]["UserPromptSubmit"] = entries
        settings.write_text(json.dumps(config), encoding="utf-8")


def smoke(monkeypatch, tmp_path, fault=None, root=None):
    check = script("verify_package")
    fake = Processes(check, fault)
    monkeypatch.setattr(check.venv.EnvBuilder, "create", lambda self, folder: None)
    monkeypatch.setattr(check.subprocess, "run", fake.run)
    check.smoke_install(tmp_path / "pkg.whl", root or tmp_path)
    return fake


def test_smoke_install_runs_install_twice_then_uninstall(tmp_path, capsys, monkeypatch):
    fake = smoke(monkeypatch, tmp_path)
    assert "install, reinstall and uninstall ok" in capsys.readouterr().out
    assert fake.calls[0][:3] == ["-m", "pip", "install"]
    assert [call[2] for call in fake.calls[2:]] == ["install", "install", "uninstall"]


@pytest.mark.parametrize("fault, message", [
    ("pip_fails", "boom"),
    ("imported_from_source", "package imported from"),
    ("duplicates", "second install changed the hook list"),
    ("drops_foreign", "foreign hook removed by install"),
    ("registers_nothing", "no FSR hook registered"),
    ("uninstall_keeps_hook", "uninstall did not restore the foreign hook only"),
])
def test_smoke_install_reports_each_broken_step(tmp_path, monkeypatch, fault, message):
    with pytest.raises(SystemExit) as stopped:
        smoke(monkeypatch, tmp_path, fault)
    assert str(stopped.value).startswith("install check failed: ") and message in str(stopped.value)


def test_smoke_install_refuses_a_temporary_folder_inside_the_project(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="temporary directory is inside the project"):
        smoke(monkeypatch, tmp_path, root=Path(tempfile.gettempdir()))
