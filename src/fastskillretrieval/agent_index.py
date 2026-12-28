"""Discover what is installed in a coding agent and build the shared search index.

Layout (one convention shared by every client, including Caronte):

    <FSR_HOME>/sources/<agent>/   staged copies, one folder per capability (read by the registry)
    <FSR_HOME>/index/<agent>/     registry state: registry.sqlite3, sources.json, index.json

Each build is published as an immutable generation with that same layout (``index_generations``);
the two folders above are copies of the active one, for readers that do not follow the pointer.

``FSR_HOME`` defaults to ``~/.fsr``. Originals are only read, never modified.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from . import coding_taxonomy, directory_catalog, index_generations, registry
from .agent_quality import MAX_LENGTH, QUALITY_VERSION, alias_lines, correct, search_terms
from .capabilities import parse_definition
from .learning_agents import COMMANDS, PROFILES
from .registry import SCHEMA_VERSION, Registry

AGENTS = ("claude", "codex")
PREFIX = {"skill": "", "agent": "agent--", "command": "cmd--"}
# Part of the index signature: bump it when fsr_project_scope changes (--if-stale).
PROJECT_SCOPE_VERSION = 1
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_IGNORED = shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".venv")


def fsr_home(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("FSR_HOME") or Path.home() / ".fsr")


def index_dir(agent: str, env=None) -> Path:
    return fsr_home(env) / "index" / agent


def sources_dir(agent: str, env=None) -> Path:
    return fsr_home(env) / "sources" / agent


@dataclass(frozen=True)
class Source:
    kind: str  # skill | agent | command
    name: str
    origin: str  # user | project | system | plugin:<name>
    path: Path  # skill: directory with SKILL.md; agent/command: the .md file

    @property
    def display(self) -> str:
        """Name as the user types it: plugin:name for plugin items, plain name otherwise."""
        return f"{self.origin[7:]}:{self.name}" if self.origin.startswith("plugin:") else self.name


def _skills(root: Path, origin: str):
    if root.is_dir():
        for directory in sorted(root.iterdir()):
            if directory.is_dir() and (directory / "SKILL.md").is_file():
                yield Source("skill", directory.name, origin, directory)


def _files(root: Path, kind: str, origin: str):
    if root.is_dir():
        for file in sorted(root.rglob("*.md")):
            if file.name.lower() != "readme.md" and file.is_file():
                relative = file.relative_to(root).with_suffix("")
                yield Source(kind, ":".join(relative.parts), origin, file)


def _json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _enabled_plugins(home: Path, project: Path | None) -> dict:
    merged: dict = {}
    files = [home / ".claude" / "settings.json", home / ".claude" / "settings.local.json"]
    if project:
        files += [
            project / ".claude" / "settings.json",
            project / ".claude" / "settings.local.json",
        ]
    for file in files:
        enabled = _json(file).get("enabledPlugins")
        if isinstance(enabled, dict):
            merged.update(enabled)
    return merged


def _plugin_sources(root: Path, name: str):
    origin = f"plugin:{name}"
    yield from _skills(root / "skills", origin)
    yield from _files(root / "agents", "agent", origin)
    yield from _files(root / "commands", "command", origin)


def _installed_plugin_root(installs: list, project: Path | None) -> Path | None:
    candidates = []
    for install in installs:
        if not isinstance(install, dict):
            continue
        scope = install.get("scope")
        if scope in ("local", "project"):
            project_path = install.get("projectPath")
            if project is None or not isinstance(project_path, str) or not project_path:
                continue
            try:
                if Path(project_path).resolve() != project:
                    continue
            except (OSError, ValueError, RuntimeError):
                continue
        location = install.get("installPath")
        if isinstance(location, str) and location and Path(location).is_dir():
            priority = 2 if scope == "local" else 1 if scope == "project" else 0
            candidates.append((priority, Path(location)))
    return max(candidates, key=lambda candidate: candidate[0])[1] if candidates else None


def _claude_plugins(base: Path, project: Path | None, enabled: dict):
    installed = _json(base / "plugins" / "installed_plugins.json").get("plugins", {})
    seen_names: set[str] = set()
    seen_paths: set[Path] = set()
    for key, installs in installed.items() if isinstance(installed, dict) else ():
        # Claude Code discovers skills-directory plugins from disk, even if an old
        # workaround added a synthetic entry to the marketplace registry.
        if key.endswith("@skills-dir") or enabled.get(key) is False or not isinstance(installs, list):
            continue
        root = _installed_plugin_root(installs, project)
        if root is None:
            continue
        resolved = root.resolve()
        if resolved in seen_paths:
            continue
        seen_paths.add(resolved)
        entry_name = key.split("@", 1)[0]
        manifest_name = _json(root / ".claude-plugin" / "plugin.json").get("name")
        seen_names.add(manifest_name if isinstance(manifest_name, str) else entry_name)
        yield from _plugin_sources(root, entry_name)

    # Marketplace precedes skills-directory plugins. Within skills directories,
    # Claude Code loads the user copy before a same-named project copy.
    skills_dirs = [base / "skills"]
    if project:
        skills_dirs.append(project / ".claude" / "skills")
    for skills in skills_dirs:
        if not skills.is_dir():
            continue
        for root in sorted(skills.iterdir()):
            manifest = _json(root / ".claude-plugin" / "plugin.json")
            name = manifest.get("name")
            if not isinstance(name, str) or not name or name in seen_names:
                continue
            if not enabled.get(f"{name}@skills-dir", manifest.get("defaultEnabled", True)):
                continue
            seen_names.add(name)
            yield from _plugin_sources(root, name)


def collect_claude(home: Path, project: Path | None = None) -> list[Source]:
    base = home / ".claude"
    project = project.resolve() if project else None
    found = [
        *_skills(base / "skills", "user"),
        *(item for item in _files(base / "agents", "agent", "user") if item.name not in PROFILES),
        *(item for item in _files(base / "commands", "command", "user") if item.name not in COMMANDS),
    ]
    if project:
        local = project / ".claude"
        found += [
            *_skills(local / "skills", "project"),
            *_files(local / "agents", "agent", "project"),
            *_files(local / "commands", "command", "project"),
        ]
    found.extend(_claude_plugins(base, project, _enabled_plugins(home, project)))
    return found


def collect_codex(home: Path, project: Path | None = None) -> list[Source]:
    base = home / ".codex"
    found = [
        *_skills(base / "skills", "user"),
        *_skills(base / "skills" / ".system", "system"),
        *_skills(home / ".agents" / "skills", "user"),
        *_files(base / "prompts", "command", "user"),
    ]
    if project:
        found += [
            *_skills(project / ".agents" / "skills", "project"),
            *_skills(project / ".codex" / "skills", "project"),
        ]
    cache = base / "plugins" / "cache"
    if cache.is_dir():
        for skill in sorted(cache.glob("**/skills/*/SKILL.md")):
            relative = skill.relative_to(cache).parts
            found.append(Source("skill", skill.parent.name, f"plugin:{relative[0]}", skill.parent))
    return found


def collect(agent: str, home: Path, project: Path | None = None) -> list[Source]:
    if agent == "claude":
        return collect_claude(home, project)
    if agent == "codex":
        return collect_codex(home, project)
    raise ValueError(f"unsupported agent: {agent}")


def project_only(
    agent: str, home: Path, project: Path | None, sources: list[Source]
) -> set[Source]:
    """The sources that are collected only because of ``project``: no other directory may see them.

    A difference, so that a project which disables or overrides a user plugin is covered too."""
    return set(sources) - set(collect(agent, home)) if project else set()


def _files_of(folder: Path) -> list[str]:
    """Relative names of the files a staged copy of ``folder`` holds."""
    found = (p.relative_to(folder) for p in folder.rglob("*") if p.is_file())
    return [p.as_posix() for p in found if not _IGNORED(str(folder), p.parts)]


def _free_folder(source: Source, taken: dict) -> str:
    """A folder name for ``source`` that no staged source has."""
    base = PREFIX[source.kind] + _UNSAFE.sub("-", source.name).strip("-")
    folder, count = base, 1
    if folder in taken:
        folder = f"{base}--{_UNSAFE.sub('-', source.origin).strip('-')}"
    while folder in taken:
        count += 1
        folder = f"{base}--{count}"
    return folder


def _copy_source(source: Source, target: Path) -> bool:
    """Copy one definition into ``target``; False when a path would be too long."""
    names = _files_of(source.path) if source.kind == "skill" else ["SKILL.md"]
    if registry.path_too_long(target, names):
        return False
    if source.kind == "skill":
        shutil.copytree(source.path, target, ignore=_IGNORED)
    else:
        target.mkdir()
        shutil.copy2(source.path, target / "SKILL.md")
    return True


def stage(
    sources: list[Source], root: Path, progress=None, skipped: list | None = None,
    private: set[Source] = frozenset(),
) -> dict[str, dict]:
    """Copy every source into <root>/<folder>/ and return folder -> descriptor.

    ``progress(position, total, source)`` is called before each copy, to show what is being read.
    A source too long to be copied is left out and added to ``skipped``."""
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    staged: dict[str, dict] = {}
    for position, source in enumerate(sources, 1):
        if progress:
            progress(position, len(sources), source)
        folder = _free_folder(source, staged)
        if not _copy_source(source, root / folder):
            if skipped is not None:
                skipped.append({"name": folder, "reason": "path_too_long"})
            continue
        staged[folder] = {"kind": source.kind, "name": source.display, "origin": source.origin}
        if source in private:
            staged[folder]["project_only"] = True
    return staged


def index_project_scope(db: sqlite3.Connection, project: str, staged: dict[str, dict]) -> None:
    """Record what only ``project`` (a real path) may see; the hook hides it elsewhere."""
    rows = [(folder, project) for folder, entry in staged.items() if entry.get("project_only")]
    if rows:
        with db:
            db.execute("CREATE TABLE fsr_project_scope (name TEXT PRIMARY KEY, root TEXT NOT NULL)")
            db.executemany("INSERT INTO fsr_project_scope VALUES (?, ?)", rows)


def focus(folder: str) -> str:
    """What a staged definition is, read from its name: 'agent--typescript-reviewer' ->
    'typescript reviewer (review reviewe)'. Agent-noun words also get their verb forms, because requests
    say "review"/"resolve" while names say "reviewer"/"resolver"; a form nobody types is harmless."""
    name = folder.removeprefix(PREFIX["agent"]).removeprefix(PREFIX["command"]).split("--")[0]
    words = [w.lower() for w in re.split(r"[^A-Za-z0-9]+", name) if w]
    verbs: list[str] = []
    for word in words:
        if len(word) >= 6 and word.endswith(("er", "or")):
            verbs += [form for form in (word[:-2], word[:-1]) if form not in words + verbs]
    return " ".join(words) + (f" ({' '.join(verbs)})" if verbs else "")


def _candidate(root: Path, item: dict, overrides: dict | None = None) -> dict:
    """Bounded candidate metadata derived from the definition itself, without a model.

    The description is prefixed with the name's own words (see ``focus``): a definition whose name says
    what it is ranks above one that merely mentions the same technology in a long description, and the
    prefix stays inside the first indexed tokens of every column."""
    source = root / item["name"] / "SKILL.md"
    parsed = parse_definition(source, "skill")
    body = parsed["definition"]["body"]
    quote = next((line.strip() for line in body.splitlines() if line.strip()), "SKILL.md")
    description = parsed["description_original"].strip()
    if len(description) < 40:
        description = (description + " " + quote).strip()
    if len(description) < 40:
        description = source.read_text(encoding="utf-8").replace("\n", " ").strip()[:1000]
    if len(description) < 40:
        raise ValueError("source_description_too_short")
    is_agent = item["name"].startswith(PREFIX["agent"])
    override = (overrides or {}).get(item["name"]) if is_agent else None
    label = focus(item["name"])
    if override:  # reviewed by the agent in use: shorter description, clearer name label
        description = override["description"]
        label = focus(PREFIX["agent"] + override["label"])
    aliases = [item["name"]]
    if is_agent:  # bilingual aliases help agents only; on skills and commands they measured as noise
        seen = {alias.lower() for alias in aliases}
        keywords = override.get("keywords") if override else None
        keyword_terms = [k for k in keywords if isinstance(k, str)] if isinstance(keywords, list) else []
        for line in alias_lines(keyword_terms) if keyword_terms else []:
            if len(aliases) < 32 and line.lower() not in seen:
                seen.add(line.lower())
                aliases.append(line)
        for line in alias_lines(search_terms(item["name"], description, stems=True)):
            if len(aliases) >= 32:
                break
            if line.lower() not in seen:
                seen.add(line.lower())
                aliases.append(line)
    if is_agent:
        room = MAX_LENGTH - len(label) - 2 if label else MAX_LENGTH
        description = correct(item["name"], description, room, keywords=False)
    if label:
        description = f"{label}: {description}"
    return {
        "description": description[:1000],
        "aliases": aliases,
        "capabilities": [
            {
                "action": "read",
                "object": item["name"],
                "scope": description[:1000],
                "evidence": {"file": "SKILL.md", "quote": quote[:4000]},
            }
        ],
        "use_when": [description[:1000]],
        "exclusions": [],
        "technologies": [],
    }


def _inventory(store: Registry) -> list[dict]:
    offset, items = 0, []
    while True:
        page = store.call("inventory", f"fsr-inventory-{offset}", offset=offset, limit=20)
        if page["status"] != "ok":
            raise RuntimeError(f"inventory_failed:{page.get('reason')}")
        items.extend(page["items"])
        offset += len(page["items"])
        if offset >= page["total"] or not page["items"]:
            return items


def _submit(store: Registry, root: Path, item: dict, overrides: dict | None) -> str | None:
    """Submit one discovered definition; the reason when it was not accepted."""
    try:
        # One definition that cannot be published must not stop the others.
        if registry.snapshot_too_long(
            store.state, item["id"], item["source_revision"], _files_of(root / item["name"]),
        ):
            raise ValueError("path_too_long")
        candidate = _candidate(root, item, overrides)
    except Exception as error:  # noqa: BLE001 - one bad definition must not stop the index
        return str(error)[:80]
    result = store.call(
        "submit",
        f"fsr-submit-{item['id']}",
        capability_id=item["id"],
        source_revision=item["source_revision"],
        candidate=candidate,
    )
    return None if result["status"] == "ok" else str(result.get("reason"))


def build_registry(
    state: Path, root: Path, log=lambda message: None, progress=None, overrides: dict | None = None,
    identity_root: Path | None = None,
) -> list[dict]:
    """Discover, submit and publish every staged folder. Returns the skipped items.

    ``progress(position, total, item, outcome)`` is called per definition; outcome is ok or skipped."""
    skipped: list[dict] = []
    store = Registry(state, root, identity_root=identity_root)
    try:
        cursor = None
        for round_number in range(200):
            arguments = {} if cursor is None else {"cursor": cursor}
            found = store.call("discover", f"fsr-discover-{round_number}", **arguments)
            if found["status"] != "ok":
                raise RuntimeError(f"discover_failed:{found.get('reason')}")
            todo = [i for i in _inventory(store) if i["state"] in ("discovered", "needs_revision")]
            for position, item in enumerate(todo, 1):
                reason = _submit(store, root, item, overrides)
                if reason is not None:
                    skipped.append({"name": item["name"], "reason": reason})
                if progress:
                    progress(position, len(todo), item, "ok" if reason is None else "skipped")
            while True:
                published = store.call("publish", "fsr-publish", batch_size=100, deadline_ms=30000)
                if published["status"] == "ok":
                    break
                if published["status"] != "in_progress":
                    raise RuntimeError(f"publish_failed:{published.get('reason')}")
            log(f"round {round_number}: {len(todo)} submitted")
            cursor = found.get("next_cursor")
            if cursor is None:
                break
    finally:
        store.close()
    return skipped


def signature(
    sources: list[Source], extra: str = "", *, coding: bool = False, catalog: str = "",
    scope: str = "",
) -> str:
    """Cheap fingerprint of what is installed: kind, name and definition file stat (plus ``extra``)."""
    digest = hashlib.sha256()
    digest.update(f"agent-quality:{QUALITY_VERSION}\n".encode())
    digest.update(f"resource-types:{coding_taxonomy.RESOURCE_TYPES_VERSION}\n".encode())
    digest.update(f"project-scope:{PROJECT_SCOPE_VERSION}:{scope}\n".encode())
    if coding:
        digest.update(f"coding-taxonomy:{coding_taxonomy.VOCABULARY_DIGEST}\n".encode())
    if extra:
        digest.update(f"review:{extra}\n".encode())
    if catalog:
        digest.update(f"directory-catalog:{catalog}\n".encode())
    for source in sorted(sources, key=lambda s: (s.kind, s.display, str(s.path))):
        file = source.path / "SKILL.md" if source.kind == "skill" else source.path
        try:
            stat = file.stat()
            mark = f"{stat.st_mtime_ns}:{stat.st_size}"
        except OSError:
            mark = "missing"
        digest.update(f"{source.kind}|{source.display}|{source.origin}|{mark}\n".encode())
    return digest.hexdigest()


def init_index(
    agent: str,
    home: Path | None = None,
    project: Path | None = None,
    env=None,
    log=lambda message: None,
    if_stale: bool = False,
    on_stage=None,
    on_item=None,
    atomic: bool = True,
) -> dict:
    """Rebuild the index for ``agent`` from scratch and return a summary.

    With ``if_stale`` the rebuild is skipped when the installed set is unchanged since the last one.
    ``atomic=False`` writes straight into <FSR_HOME>, for a home that is itself not yet published.
    """
    with index_generations.writer_lock(fsr_home(env), agent) if atomic else nullcontext():
        return _publish_index(
            agent, home or Path.home(), project, env, log, if_stale, on_stage, on_item, atomic
        )


def _publish_index(agent, home, project, env, log, if_stale, on_stage, on_item, atomic) -> dict:
    started, data = time.time(), fsr_home(env)
    sources = collect(agent, home, project)
    from . import agent_review  # late: agent_review imports this module

    catalog = directory_catalog.for_index(home, project, data, env)
    private = project_only(agent, home, project, sources)
    # The root and the private set: a copy of the project elsewhere must not look up to date.
    root = os.path.realpath(project) if private else ""
    fingerprint = signature(
        sources, agent_review.digest(agent, env), coding=agent == "claude", catalog=catalog.digest,
        scope="\n".join([root, *sorted(f"{s.kind}|{s.display}|{s.origin}" for s in private)]),
    )
    if atomic and if_stale:
        unchanged = index_generations.current(data, agent, fingerprint)
        if unchanged:
            return unchanged
    log(f"Found {len(sources)} items: " + ", ".join(
        f"{sum(1 for s in sources if s.kind == kind)} {kind}s" for kind in PREFIX
    ))
    with index_generations.staging(data, agent) if atomic else nullcontext(data) as target:
        stamp = {"generation": target.name} if atomic else {}
        summary = _build(agent, sources, target, fingerprint, env, log, on_stage, on_item,
                         started, stamp, catalog, (root, private))
        if atomic:
            index_generations.publish(data, agent, target)
            summary.update(index_generations.mirror(data, agent, target))
    return summary


def _build(
    agent, sources, target, fingerprint, env, log, on_stage, on_item, started, stamp, catalog,
    scope,
) -> dict:
    """Stage and index ``sources`` inside ``target``, a home nobody is reading yet."""
    from . import agent_review

    root, state = target / "sources" / agent, target / "index" / agent
    uncopied: list[dict] = []
    project, private = scope
    staged = stage(sources, root, on_stage, uncopied, private)
    state.mkdir(parents=True, exist_ok=True)
    skipped = uncopied + build_registry(
        state, root, log, on_item, agent_review.overrides(agent, env, root), sources_dir(agent, env)
    )
    db = sqlite3.connect(state / "registry.sqlite3")
    try:
        published = db.execute("SELECT COUNT(*) FROM capability_fts").fetchone()[0]
        if agent == "claude":
            with db:
                coding_taxonomy.index_facets(db, staged)
        coding_taxonomy.index_resource_types(db, staged)
        index_project_scope(db, project, staged)
        compiled = directory_catalog.compile_index(db, catalog, staged)
    finally:
        db.close()
    (state / "sources.json").write_text(json.dumps(staged, ensure_ascii=False), encoding="utf-8")
    kinds = {kind: sum(1 for s in sources if s.kind == kind) for kind in PREFIX}
    summary = {
        "status": "ok",
        "agent": agent,
        "signature": fingerprint,
        "rebuilt": True,
        "index": str(index_dir(agent, env)),
        "found": kinds,
        "catalog": compiled,
        "published": published,
        "skipped": skipped[:20],
        "skipped_count": len(skipped),
        "seconds": round(time.time() - started, 1),
        **stamp,
    }
    (state / "index.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    return summary
