"""Removing one client must not damage the other one, nor anybody else's settings."""

import json
import os
import subprocess
import sys

import pytest

from fastskillretrieval import install_agent
from fastskillretrieval.install_agent import LISTING_MOD, MARKER, PLUGIN_DIRS, install, uninstall

CLIENTS = {"claude": (".claude", "settings.json"), "codex": (".codex", "hooks.json")}


def _sandbox(tmp_path):
    return tmp_path / "home", {"FSR_HOME": str(tmp_path / "fsr")}


def _settings(home, client):
    return home.joinpath(*CLIENTS[client])


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_uninstall_codex_keeps_claude_listing_mod(tmp_path):
    home, env = _sandbox(tmp_path)
    mod = tmp_path / "fsr" / "mods" / LISTING_MOD
    install("claude", home=home, env=env)
    install("codex", home=home, env=env)

    uninstall("codex", home=home, env=env)

    assert (mod / ".claude-plugin" / "plugin.json").is_file()
    assert _read(_settings(home, "claude"))["env"][PLUGIN_DIRS].split(os.pathsep) == [str(mod)]
    assert (tmp_path / "fsr" / "hooks" / MARKER).is_file()


def test_uninstall_claude_removes_mod_and_keeps_codex(tmp_path):
    home, env = _sandbox(tmp_path)
    install("claude", home=home, env=env)
    install("codex", home=home, env=env)
    codex = _settings(home, "codex").read_bytes()

    uninstall("claude", home=home, env=env)

    assert not (tmp_path / "fsr" / "mods" / LISTING_MOD).exists()
    assert "env" not in _read(_settings(home, "claude"))
    assert _settings(home, "codex").read_bytes() == codex
    assert MARKER in codex.decode("utf-8")
    assert (tmp_path / "fsr" / "hooks" / MARKER).is_file()
    assert (home / ".codex" / "prompts" / "fsr-init-index.md").is_file()


def test_repeated_install_and_uninstall_keep_foreign_settings(tmp_path):
    home, env = _sandbox(tmp_path)
    events = ("UserPromptSubmit", "SessionStart", "Stop", "PreToolUse", "PostToolUse",
              "Notification")
    initial = {}
    for client in CLIENTS:
        initial[client] = {
            "model": client,
            "env": {"KEEP_ME": "1",
                    PLUGIN_DIRS: os.pathsep.join(
                        [str(tmp_path / "mod-a"), str(tmp_path / "mod-b")])},
            "hooks": {event: [{"hooks": [{"type": "command", "command": f"echo {client} {event}"}]}]
                      for event in events},
        }
        path = _settings(home, client)
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(initial[client]), encoding="utf-8")

    for client in CLIENTS:
        install(client, home=home, env=env)
        install(client, home=home, env=env)
    for client in CLIENTS:
        uninstall(client, home=home, env=env)
        uninstall(client, home=home, env=env)

    for client in CLIENTS:
        assert _read(_settings(home, client)) == initial[client]


MINIMUM = "Node.js 22.16 or later in the 22 series, or 24 or later"
# Preloaded into the real node to reproduce what unsuitable runtimes do with node:sqlite.
STUB = """const Module = require('node:module');
const load = Module._load;
Module._load = function (request, ...rest) {
  if (request !== 'node:sqlite') return load.call(this, request, ...rest);
  %s
};
"""
BROKEN = {
    "no sqlite": "throw new Error('No such built-in module: node:sqlite');",
    "no fts5": "return {DatabaseSync: class { exec(sql) {"
               " if (/USING fts5/i.test(sql)) throw new Error('no such module: fts5'); } }};",
}


def _assert_installed(result, home):
    assert result["status"] == "ok"
    assert MARKER in _settings(home, "codex").read_text(encoding="utf-8")
    assert (home / ".codex" / "prompts" / "fsr-init-index.md").is_file()


@pytest.mark.parametrize("case", ["absent", "no sqlite", "no fts5"])
def test_install_warns_when_node_lacks_fts5(tmp_path, monkeypatch, case):
    home, env = _sandbox(tmp_path)
    if case == "absent":
        monkeypatch.setenv("PATH", str(tmp_path))
    else:
        stub = tmp_path / "stub.cjs"
        stub.write_text(STUB % BROKEN[case], encoding="utf-8")
        version = subprocess.run(["node", "--version"], capture_output=True, text=True)
        monkeypatch.setenv("NODE_OPTIONS", f'--require "{stub.as_posix()}"')

    result = install("codex", home=home, env=env)

    _assert_installed(result, home)
    assert MINIMUM in result["warning"]
    if case == "absent":
        assert "not found on PATH" in result["warning"]
    else:
        assert f"Node.js {version.stdout.strip()} " in result["warning"]


def test_install_has_no_warning_with_supported_node(tmp_path):
    home, env = _sandbox(tmp_path)

    result = install("codex", home=home, env=env)

    _assert_installed(result, home)
    assert "warning" not in result
    command = (home / ".codex" / "prompts" / "fsr-init-index.md").read_text(encoding="utf-8")
    assert f'"{sys.executable}" -m fastskillretrieval' in command


@pytest.mark.parametrize("error", [
    subprocess.TimeoutExpired("node", 10), PermissionError("denied"),
])
def test_install_reports_unverified_node_not_a_missing_one(tmp_path, monkeypatch, error):
    home, env = _sandbox(tmp_path)

    def fail(command, **options):
        assert 0 < options["timeout"] <= 30
        raise error

    monkeypatch.setattr(install_agent.subprocess, "run", fail)

    result = install("codex", home=home, env=env)

    _assert_installed(result, home)
    assert "could not check" in result["warning"]
    assert "not found" not in result["warning"]
    assert MINIMUM in result["warning"]


def test_install_reports_unknown_version_when_node_prints_none(tmp_path, monkeypatch):
    home, env = _sandbox(tmp_path)
    monkeypatch.setattr(
        install_agent.subprocess, "run",
        lambda command, **options: subprocess.CompletedProcess(command, 1, "", "boom"),
    )

    assert "unknown version" in install("codex", home=home, env=env)["warning"]


def _resolver(tmp_path):
    return tmp_path / "fsr" / "hooks" / "fsr-index-profile.cjs"


def test_codex_alone_gets_the_generation_resolver(tmp_path):
    home, env = _sandbox(tmp_path)
    install("codex", home=home, env=env)
    assert _resolver(tmp_path).is_file()
    uninstall("codex", home=home, env=env)
    assert not _resolver(tmp_path).exists()


@pytest.mark.parametrize("first,second", [("codex", "claude"), ("claude", "codex")])
def test_generation_resolver_stays_while_one_client_needs_it(tmp_path, first, second):
    home, env = _sandbox(tmp_path)
    install("claude", home=home, env=env)
    install("codex", home=home, env=env)
    uninstall(first, home=home, env=env)
    assert _resolver(tmp_path).is_file()
    uninstall(second, home=home, env=env)
    assert not _resolver(tmp_path).exists()
