"""Build and publish a project-local Claude index with validated distilled cues."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import uuid
from pathlib import Path

from . import agent_index, coding_taxonomy, directory_catalog
from .index_generations import update_pointer

SCHEMA = 1
CATEGORIES = {"agent": "agents", "skill": "skills"}
CARD_SECTIONS = {"Quando usarla": "use_when", "Parole chiave": "keywords"}
CARD_LIMIT = 64 * 1024
RECEIPT = re.compile(rb"<!-- fsr-card: 1 ([0-9a-f]{64}) ([0-9a-f]{64}) -->")
IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# 32 hex digits under generations/ up to 0.4.2; new builds use 12 under g/ (short Windows paths).
GENERATION = re.compile(r"[0-9a-f]{12}|[0-9a-f]{32}")
MODEL_FILES = ("model.onnx", "tokenizer.json")


def project_root(project: Path) -> Path:
    start = project.resolve(strict=True)
    if not start.is_dir():
        raise ValueError(f"Not a project directory: {project}")
    return next((p for p in (start, *start.parents) if (p / ".git").exists()), start)


def owned_directory(folder: Path, *, create=False) -> bool:
    if create:
        folder.mkdir(exist_ok=True, mode=0o700)
    return folder.is_dir() and folder.resolve() == folder


def regular_file(path: Path) -> bool:
    return path.is_file() and path.resolve() == path


def file_hash(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def card_name(identity: str) -> str:
    suffix = hashlib.sha256(identity.encode()).hexdigest()[:16]
    return f"{identity[:64]}--{suffix}.md"


def card_bytes(folder: Path, file: Path) -> bytes | None:
    try:
        if file.parent != folder or not regular_file(file):
            return None
        with file.open("rb") as stream:
            return stream.read(CARD_LIMIT + 1)
    except (OSError, RuntimeError):
        return None


def card_sections(body: str) -> dict[str, list[str]]:
    sections = {}
    for block in body.split("\n## ")[1:]:
        heading, _, content = block.partition("\n")
        if heading not in CARD_SECTIONS:
            continue
        key = CARD_SECTIONS[heading]
        lines = content.strip().splitlines()
        if key in sections:
            raise ValueError("Invalid card section")
        if lines == ["—"]:
            sections[key] = []
            continue
        bullets = []
        for line in lines:
            if line.startswith("- "):
                bullets.append(line[2:])
            elif bullets:
                bullets[-1] += " " + line.strip()
            else:
                raise ValueError("Invalid card bullet")
        bullets = [" ".join(line.split()) for line in bullets]
        if len(bullets) > 6:
            raise ValueError("Invalid card section")
        if not all(
            0 < len(line.encode("utf-16-le")) // 2 <= 250 for line in bullets
        ):
            raise ValueError("Invalid card bullet")
        sections[key] = bullets
    if set(sections) != set(CARD_SECTIONS.values()) or not sections["use_when"]:
        raise ValueError("Missing card cues")
    return sections


def read_card(cards: Path, identity: str, kind: str, source: Path) -> tuple[str, dict]:
    if not IDENTITY.fullmatch(identity):
        return "invalid", {}
    folder = cards / CATEGORIES[kind]
    file = folder / card_name(identity)
    if not file.exists() and not file.is_symlink():
        return "missing", {}
    try:
        if not owned_directory(cards) or not owned_directory(folder):
            return "invalid", {}
        raw = card_bytes(folder, file)
        if raw is None or len(raw) > CARD_LIMIT:
            return "invalid", {}
        header, _, body = raw.partition(b"\n")
        match = RECEIPT.fullmatch(header)
        if not match or hashlib.sha256(body).hexdigest().encode() != match[2]:
            return "invalid", {}
        original = match[1].decode()
        if not regular_file(source) or original != file_hash(source):
            return "stale", {}
        text = body.decode("utf-8")
        metadata = text.split("\n## ", 1)[0].splitlines()
        if not all(
            line in metadata for line in (
                f"- ID: {identity}", f"- Tipo: {kind}",
                f"- Impronta della definizione originale: {original}",
            )
        ):
            return "invalid", {}
        return "applied", card_sections(text)
    except (OSError, ValueError):
        return "invalid", {}


def enrich(index: Path, staged_sources: Path, cards: Path) -> dict[str, int]:
    """Append validated positive cues in an already isolated Claude index."""
    index, staged_sources, cards = index.absolute(), staged_sources.absolute(), cards.absolute()
    sources = json.loads((index / "sources.json").read_text(encoding="utf-8"))
    counts = dict.fromkeys(("applied", "missing", "invalid", "stale", "commands_ignored"), 0)
    cues = {}
    db = sqlite3.connect(index / "registry.sqlite3")
    try:
        rows = db.execute(
            "SELECT c.id,c.name,f.use_when FROM capabilities c JOIN capability_fts f "
            "ON c.id=f.capability_id WHERE c.status='enabled' ORDER BY c.name"
        ).fetchall()
        with db:
            for capability_id, identity, existing in rows:
                kind = sources[identity]["kind"]
                if kind not in CATEGORIES:
                    counts["commands_ignored"] += 1
                    continue
                state, sections = read_card(
                    cards, identity, kind, staged_sources / identity / "SKILL.md"
                )
                counts[state] += 1
                if state != "applied":
                    continue
                coding_taxonomy.index_distilled_facets(db, identity, kind, sections["use_when"])
                existing = (existing or "").lower()
                use_when = " ".join(dict.fromkeys(
                    line for line in sections["use_when"] if line.lower() not in existing
                ))
                keywords = " ".join(dict.fromkeys(sections["keywords"]))
                db.execute(
                    "UPDATE capability_fts SET use_when=trim(coalesce(use_when,'') || ' ' || ?), "
                    "aliases=trim(coalesce(aliases,'') || ' ' || ?) WHERE capability_id=?",
                    (use_when, keywords, capability_id),
                )
                cues[identity] = {"use_when": use_when, "keywords": keywords}
    finally:
        db.close()
    (index / "distilled-cues.json").write_text(
        json.dumps(cues, ensure_ascii=False), encoding="utf-8"
    )
    return counts


def source_files(folder: Path, ancestors=()):
    resolved = folder.resolve(strict=True)
    if resolved in ancestors:
        raise ValueError(f"Circular skill source: {folder}")
    children = sorted(folder.iterdir())
    ignored = agent_index._IGNORED(str(folder), [path.name for path in children])
    for path in children:
        if path.name in ignored:
            continue
        if path.is_dir():
            yield from source_files(path, (*ancestors, resolved))
        elif path.is_file():
            yield path


def input_signature(
    home: Path, project: Path, cards: Path, review: Path, model: Path | None, env=None
) -> str:
    digest = hashlib.sha256()

    def add(*parts):
        digest.update((json.dumps(parts, ensure_ascii=False) + "\n").encode())

    add("distilled-index", SCHEMA)
    sources = agent_index.collect("claude", home, project)
    catalog = directory_catalog.for_index(home, project, project / ".fsr", env)
    add(agent_index.signature(sources, coding=True, catalog=catalog.digest))
    for source in sources:
        add(source.kind, source.origin, source.name, str(source.path))
        files = source_files(source.path) if source.kind == "skill" else (source.path,)
        for path in files:
            add(str(path), file_hash(path))
    if review.is_file():
        add("review", file_hash(review))
    if owned_directory(cards):
        for category in CATEGORIES.values():
            folder = cards / category
            if owned_directory(folder):
                for file in sorted(folder.glob("*.md")):
                    raw = card_bytes(folder, file)
                    content = None if raw is None else hashlib.sha256(raw).hexdigest()
                    add(category, file.name, content)
    if model is not None:
        add("model", str(model), *(file_hash(model / name) for name in MODEL_FILES))
    return digest.hexdigest()


def generation_dir(root: Path, generation: str) -> Path:
    return root / ("g" if len(generation) == 12 else "generations") / generation


def current_index(root: Path, signature: str, compound: bool) -> dict | None:
    try:
        pointer = root / "current.json"
        if not regular_file(pointer):
            return None
        current = json.loads(pointer.read_text(encoding="utf-8"))
        generation = current.get("generation")
        if (
            current.get("version") != SCHEMA
            or not isinstance(generation, str)
            or not GENERATION.fullmatch(generation)
        ):
            return None
        active = generation_dir(root, generation)
        index = active / "index" / "claude"
        if not owned_directory(active / "sources" / "claude"):
            return None
        files = ["index.json", "sources.json", "registry.sqlite3", "distilled-cues.json"]
        if compound:
            files.append("compound.sqlite3")
            if not all(regular_file(active / "model" / name) for name in MODEL_FILES):
                return None
        if not all(regular_file(index / name) for name in files):
            return None
        summary = json.loads((index / "index.json").read_text(encoding="utf-8"))
        if summary.get("signature") == signature:
            return {**summary, "status": "current", "rebuilt": False}
    except (OSError, ValueError, AttributeError):
        return None
    return None


def _isolated_env(target: Path, env) -> dict:
    """The environment of a build inside ``target``; an explicit catalog choice is kept."""
    isolated = {"FSR_HOME": str(target)}
    chosen = (os.environ if env is None else env).get("FSR_CATALOG_DIR")
    if chosen:
        isolated["FSR_CATALOG_DIR"] = chosen
    return isolated


def build_distilled_index(
    project: Path,
    *,
    home: Path | None = None,
    env=None,
    model: Path | None = None,
    if_stale=False,
    log=lambda _: None,
    on_stage=None,
    on_item=None,
) -> dict:
    project = project_root(project)
    home = home or Path.home()
    review = agent_index.fsr_home(env) / "review" / "claude.json"
    local = project / ".fsr"
    root = local / "experimental-index"
    generations = root / "g"
    for folder in (local, root, generations):
        if not owned_directory(folder, create=True):
            raise ValueError(f"Unsafe experimental index directory: {folder}")
    cards = local / "distilled"
    model = model.resolve(strict=True) if model is not None else None
    signature = input_signature(home, project, cards, review, model, env)
    if if_stale:
        current = current_index(root, signature, model is not None)
        if current:
            return current
    generation = uuid.uuid4().hex[:12]
    target = generation_dir(root, generation)
    target.mkdir(mode=0o700)
    published = False
    try:
        if review.is_file():
            (target / "review").mkdir()
            shutil.copyfile(review, target / "review" / "claude.json")
        isolated_env = _isolated_env(target, env)
        summary = agent_index.init_index(
            "claude", home=home, project=project, env=isolated_env, log=log,
            on_stage=on_stage, on_item=on_item, atomic=False,
        )
        index = agent_index.index_dir("claude", isolated_env)
        staged = agent_index.sources_dir("claude", isolated_env)
        distilled = enrich(index, staged, cards)
        if model is not None:
            from .compound import build

            copied_model = target / "model"
            copied_model.mkdir()
            for name in MODEL_FILES:
                shutil.copyfile(model / name, copied_model / name)
            build(index, copied_model)
        if signature != input_signature(home, project, cards, review, model, env):
            raise ValueError("Experimental index inputs changed during the build")
        summary.update(
            signature=signature, generation=generation, distilled=distilled,
            compound=model is not None,
        )
        (index / "index.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
        update_pointer(root, generation)
        published = True
        return summary
    finally:
        if not published:
            shutil.rmtree(target)
