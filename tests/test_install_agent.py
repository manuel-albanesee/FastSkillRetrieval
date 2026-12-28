"""Removing one client must not damage the other one, nor anybody else's settings."""

import json
import os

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
    events = ("UserPromptSubmit", "SessionStart", "Stop", "PreToolUse", "PostToolUse", "Notification")
    initial = {}
    for client in CLIENTS:
        initial[client] = {
            "model": client,
            "env": {"KEEP_ME": "1",
                    PLUGIN_DIRS: os.pathsep.join([str(tmp_path / "mod-a"), str(tmp_path / "mod-b")])},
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
