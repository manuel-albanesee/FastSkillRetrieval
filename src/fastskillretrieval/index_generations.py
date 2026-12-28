"""Atomic publication of the base index as immutable generations.

    <home>/g/<agent>/<12 hex>/index/<agent>/     registry state of one build
    <home>/g/<agent>/<12 hex>/sources/<agent>/   the definitions that build indexed
    <home>/g/<agent>/current.json                the only thing a publication changes

Names are short on purpose: Windows limits paths to 260 characters.

A generation goes staging -> validated -> active -> retired. A reader resolves the pointer once per
event and reads everything from that directory. <home>/index/<agent> and <home>/sources/<agent> stay
populated as copies for readers that do not know the pointer; only readers of the pointer get the
atomicity guarantee.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA = 1
GENERATION = re.compile(r"[0-9a-f]{12}")
# A retired generation may still be open by a reader, or its file paths quoted in a conversation.
GRACE_SECONDS = 24 * 60 * 60
LOCK_SECONDS = 600
PARTS = ("sources", "index")  # mirror order


def update_pointer(root: Path, generation: str, **history) -> None:
    fd, filename = tempfile.mkstemp(dir=root)
    tmp = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as pointer:
            json.dump({"version": SCHEMA, "generation": generation, **history}, pointer)
            pointer.flush()
            os.fsync(pointer.fileno())
        for attempt in range(50):
            try:
                os.replace(tmp, root / "current.json")
                break
            except PermissionError:  # Windows: a reader has the old pointer open
                if attempt == 49:
                    raise
                time.sleep(0.02)
    finally:
        tmp.unlink(missing_ok=True)


def generations_root(home: Path, agent: str) -> Path:
    return home / "g" / agent


@contextmanager
def writer_lock(home: Path, agent: str):
    """One writer per home and client. The OS drops SQLite's file lock if the process dies."""
    root = generations_root(home, agent)
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "writer.lock", timeout=LOCK_SECONDS, isolation_level=None)
    try:
        try:
            db.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            raise RuntimeError(
                f"index_busy: another process is still writing the {agent} index "
                f"({error}); retry later"
            ) from error
        collect_garbage(home, agent)  # leftovers of a writer that was killed
        yield
    finally:
        db.close()


def _pointer(home: Path, agent: str) -> dict | None:
    path = generations_root(home, agent) / "current.json"
    try:
        if path.is_symlink():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        if value["version"] != SCHEMA or not GENERATION.fullmatch(value["generation"]):
            return None
        return value
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _real_dir(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _real_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def _directory(home: Path, agent: str, name) -> Path | None:
    """The generation ``name`` when its layout is complete and made of real files, else None."""
    if not isinstance(name, str) or not GENERATION.fullmatch(name):
        return None
    root = generations_root(home, agent)
    generation = root / name
    index = generation / "index" / agent
    folders = (
        root.parent,
        root,
        generation,
        index.parent,
        index,
        generation / "sources",
        generation / "sources" / agent,
    )
    files = [index / file for file in ("index.json", "sources.json", "registry.sqlite3")]
    auxiliary = [Path(f"{files[-1]}{suffix}") for suffix in ("-wal", "-shm", "-journal")]
    complete = (
        all(map(_real_dir, folders))
        and all(map(_real_file, files))
        and all(map(_real_file, filter(os.path.lexists, auxiliary)))
    )
    return generation if complete else None


def active(home: Path, agent: str) -> Path | None:
    pointer = _pointer(home, agent)
    return _directory(home, agent, pointer["generation"]) if pointer else None


def data_home(home: Path, agent: str) -> Path:
    """Where one read operation takes index and sources from. Resolve once, then reuse."""
    return active(home, agent) or home


def current(home: Path, agent: str, signature: str) -> dict | None:
    """The active generation's summary when it was built from ``signature``; repairs the mirror."""
    generation = active(home, agent)
    if not generation:
        return None
    try:
        summary = json.loads(
            (generation / "index" / agent / "index.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    if summary.get("signature") != signature:
        return None
    result = {**summary, "status": "current", "rebuilt": False}
    if not mirrored(home, agent, generation.name):
        result.update(mirror(home, agent, generation))
    return result


@contextmanager
def staging(home: Path, agent: str):
    """A new private generation directory, removed on exit unless it became the active one."""
    generation = generations_root(home, agent) / uuid.uuid4().hex[:12]
    generation.mkdir(mode=0o700)
    try:
        yield generation
    finally:
        pointer = _pointer(home, agent)
        if not pointer or pointer["generation"] != generation.name:
            shutil.rmtree(generation, ignore_errors=True)


def validate(generation: Path, agent: str) -> None:
    index = generation / "index" / agent
    db = sqlite3.connect(index / "registry.sqlite3")
    try:
        check = db.execute("PRAGMA integrity_check").fetchone()[0]
        enabled = [
            row[0] for row in db.execute("SELECT name FROM capabilities WHERE status='enabled'")
        ]
    finally:
        db.close()
    if check != "ok":
        raise ValueError(f"invalid_generation: registry integrity check failed: {check}")
    sources = json.loads((index / "sources.json").read_text(encoding="utf-8"))
    unmapped = [name for name in enabled if name not in sources]
    absent = [
        name
        for name in sources
        if not (generation / "sources" / agent / name / "SKILL.md").is_file()
    ]
    if unmapped or absent:
        raise ValueError(
            f"invalid_generation: unmapped={unmapped[:5]} without_definition={absent[:5]}"
        )


def _sync_path(path: Path, flags: int) -> None:
    try:
        descriptor = os.open(path, flags)
    except PermissionError:
        if os.name != "nt":
            raise
        return  # a read-only copy cannot be flushed on Windows
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def sync(generation: Path) -> None:
    """Put a staged generation on disk, so a power cut cannot leave the pointer ahead of it."""
    writable = os.O_RDWR if os.name == "nt" else os.O_RDONLY  # Windows flushes write handles only
    for folder, _, files in os.walk(generation):
        for name in files:
            _sync_path(Path(folder, name), writable)
        if os.name != "nt":  # directory entries too; Windows cannot open a directory
            _sync_path(Path(folder), os.O_RDONLY)
    if os.name != "nt":
        _sync_path(generation.parent, os.O_RDONLY)


def publish(home: Path, agent: str, generation: Path) -> None:
    """validated -> active: check and flush the staged generation, then replace only the pointer."""
    validate(generation, agent)
    sync(generation)
    _activate(home, agent, generation.name)


def _activate(home: Path, agent: str, name: str) -> None:
    root, now = generations_root(home, agent), time.time()
    pointer = _pointer(home, agent)
    if pointer:
        retired = dict(pointer.get("retired") or {})
        previous = pointer["generation"]
        retired[previous] = now
        if not _directory(home, agent, previous):
            previous = pointer.get("previous")
    else:  # no readable history: give whatever is there the full grace period
        retired = {path.name: now for path in root.iterdir() if GENERATION.fullmatch(path.name)}
        previous = None
    retired.pop(name, None)
    update_pointer(root, name, previous=previous, retired=retired)
    collect_garbage(home, agent)


def _kept(pointer: dict | None) -> set:
    """The active, previous and recently retired generations."""
    if not pointer:
        return set()
    recent = {
        name
        for name, since in (pointer.get("retired") or {}).items()
        if time.time() - since < GRACE_SECONDS
    }
    return {pointer["generation"], pointer.get("previous")} | recent


def _discard(path: Path, name: str) -> None:
    trash = path.parent / f"{name}.trash"
    try:
        if path != trash:
            os.replace(path, trash)  # Windows refuses while a file is open: retried next time
    except OSError:
        return
    shutil.rmtree(trash, ignore_errors=True)


def collect_garbage(home: Path, agent: str) -> None:
    """Remove what is not active, previous or recently retired. Call only under ``writer_lock``."""
    root = generations_root(home, agent)
    pointer = _pointer(home, agent)
    if pointer is None and (root / "current.json").exists():
        return  # unreadable history: delete nothing
    keep = _kept(pointer)
    for path in root.iterdir():
        if path.name.startswith("tmp"):  # a pointer a killed writer never installed
            path.unlink(missing_ok=True)
        name = path.name.removesuffix(".trash")
        if GENERATION.fullmatch(name) and name not in keep:
            _discard(path, name)


def rollback(home: Path, agent: str) -> dict:
    """Point back to the previous generation that still validates, and refresh the mirror."""
    with writer_lock(home, agent):
        pointer = _pointer(home, agent) or {}
        retired = pointer.get("retired") or {}
        for name in [pointer.get("previous"), *sorted(retired, key=retired.get, reverse=True)]:
            generation = _directory(home, agent, name)
            if not generation or name == pointer.get("generation"):
                continue
            try:
                validate(generation, agent)
            except (OSError, ValueError, sqlite3.Error):
                continue
            _activate(home, agent, name)
            return {
                "status": "ok",
                "agent": agent,
                "generation": name,
                "replaced": pointer["generation"],
                **mirror(home, agent, generation),
            }
    return {"status": "rejected", "agent": agent, "reason": "no_previous_generation"}


def mirrored(home: Path, agent: str, name: str) -> bool:
    index = home / "index" / agent
    try:
        summary = json.loads((index / "index.json").read_text(encoding="utf-8"))
        return (
            summary.get("generation") == name
            and all((index / file).is_file() for file in ("sources.json", "registry.sqlite3"))
            and (home / "sources" / agent).is_dir()
        )
    except (OSError, ValueError, AttributeError):
        return False


def _copy_aside(folders) -> None:
    """Copy every (live, source) next to the live folder, before any of them is touched."""
    for live, source in folders:
        for suffix in (".building", ".old"):
            shutil.rmtree(f"{live}{suffix}", ignore_errors=True)
        live.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, f"{live}.building")


def _swap(folders, swapped: list) -> None:
    """Put the copies in place, recording in ``swapped`` what a failure would have to undo."""
    for live, _ in folders:
        existed = live.exists()
        if existed:
            os.replace(live, f"{live}.old")
        swapped.append((live, existed))
        os.replace(f"{live}.building", live)


def _undo_swap(swapped: list) -> None:
    for live, existed in reversed(swapped):  # both old or both new
        try:
            if live.exists():
                os.replace(live, f"{live}.building")
            if existed:
                os.replace(f"{live}.old", live)
        except OSError:
            pass


def mirror(home: Path, agent: str, generation: Path) -> dict:
    """Refresh the legacy copies. A failure leaves the generation published and is only reported."""
    folders = [(home / part / agent, generation / part / agent) for part in PARTS]
    swapped: list = []
    try:
        _copy_aside(folders)
        _swap(folders, swapped)
    except OSError as error:
        _undo_swap(swapped)
        for live, _ in folders:
            shutil.rmtree(f"{live}.building", ignore_errors=True)
        return {"mirror_error": str(error)[:200]}
    for live, _ in folders:
        shutil.rmtree(f"{live}.old", ignore_errors=True)
    return {}
