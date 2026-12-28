"""Folder catalog of installed resources: reference cards, compiled into ``fsr_directory_facets``.

    <root>/<domain>/<technology|general>/<activity|general>/<skills|agents|commands>/<name>.<kind>.md
    <root>/**/CONTEXT.md    folder contract: validated front matter only, prose is never read

A card names a resource by origin, kind and name; the definition stays where it is installed.
Everything read here is data: nothing is executed, followed or copied into a prompt.
"""

import hashlib
import json
import os
import random
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from sqlite3 import Connection

import yaml

from . import coding_taxonomy

SCHEMA_VERSION = 1
MAX_FILES = 2000
MAX_BYTES = 16 * 1024
CONTRACT = "CONTEXT.md"
LOCK = "inventory.lock.json"
# Folder of a resource that names no single technology, or serves no single activity.
GENERAL = "general"
KINDS = {"skills": "skill", "agents": "agent", "commands": "command"}
DATABASES = {"postgresql", "mysql", "sqlite", "sqlserver", "sql", "oracle", "redis", "prisma"}
_SEGMENT = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_RESERVED = {"con", "prn", "aux", "nul", *(f"{p}{n}" for p in ("com", "lpt") for n in range(10))}
_CARD_ID = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
_ORIGIN = re.compile(r"user|project|system|plugin:[A-Za-z0-9._@-]+")
_NAME = re.compile(r"(?!.*\.\.)[A-Za-z0-9._-]+(?::[A-Za-z0-9._-]+)*")
_CARD_REQUIRED = {"schema", "id", "mode", "source", "aliases"}
_CARD_FIELDS = _CARD_REQUIRED | {"exclude", "related", "proposed"}
_CONTRACT_FIELDS = {"concept", "aliases", "exclude", "scope"}
# libyaml reads ten times faster but does not accept the same documents (tabs, directives, tags,
# escapes, "?" keys, deep nesting): it gets only the plain subset on which the two parsers agree.
_C_LOADER = getattr(yaml, "CSafeLoader", None)
_PLAIN = re.compile(r"""(?:[\w \n\-.,\[\]{}'"+#/]|:(?![^ \n\w]))*""")
_NESTED_DASHES = re.compile(r"- +-(?![^ \n])")


class _Rejected(ValueError):
    """The message is the diagnosis."""


@dataclass(frozen=True)
class Card:
    card_id: str
    identity: str  # origin|kind|name, never the staging key
    path: str  # logical path inside the catalog
    facts: tuple[tuple[str, str, str], ...]  # (dimension, concept, own|inherited)
    revision: str
    related: tuple[str, ...] = ()
    name: str = ""  # staging key, known only after ``resolve``


@dataclass(frozen=True)
class Catalog:
    status: str  # ok | absent | invalid
    cards: tuple[Card, ...] = ()
    diagnostics: tuple[dict, ...] = ()
    digest: str = ""
    references: tuple[tuple[str, str], ...] = ()  # (path, identity) of every readable card
    note: str | None = None


def _identity(origin: str, kind: str, name: str) -> str:
    return f"{origin}|{kind}|{name}"


def _require(condition, reason: str) -> None:
    if not condition:
        raise _Rejected(reason)


# --- roots --------------------------------------------------------------------------------


def distributed_root() -> Path:
    """The catalog shipped with FSR: package data once installed, else the repository folder."""
    packaged = Path(__file__).with_name("fsr_catalog")
    return packaged if packaged.is_dir() else Path(__file__).parents[2] / "fsr-catalog"


def select_root(home: Path, project: Path | None, data_home: Path, env=None):
    """Return (root, note). A project's own catalog is compiled only into an index that lives inside
    that project: an index in a shared FSR_HOME is read from every other project too."""
    env = os.environ if env is None else env
    if env.get("FSR_CATALOG_DIR"):  # an explicit choice of the user
        return Path(env["FSR_CATALOG_DIR"]), None
    note = None
    if project is not None and os.path.lexists(project / "fsr-catalog"):
        own, base = project / "fsr-catalog", project.resolve()
        if own.resolve() != base / "fsr-catalog":
            note = "project_catalog_is_a_link"
        elif base != home.resolve() and data_home.resolve().is_relative_to(base):
            return own, None
        else:
            note = "project_catalog_ignored_in_shared_index"
    return distributed_root(), note


def for_index(home: Path, project: Path | None, data_home: Path, env=None) -> Catalog:
    root, note = select_root(home, project, data_home, env)
    return replace(load(root), note=note)


# --- reading ------------------------------------------------------------------------------


def _loader(text: str):
    plain = (
        len(text) <= MAX_BYTES
        and _PLAIN.fullmatch(text)
        and text.count("[") + text.count("{") <= 64
        and not _NESTED_DASHES.search(text)
    )
    return (_C_LOADER if plain else None) or yaml.SafeLoader


def _front(raw: bytes):
    """The YAML front matter, or None when the file has none."""
    try:
        lines = unicodedata.normalize("NFC", raw.decode("utf-8-sig")).splitlines()
        if not lines or lines[0].rstrip() != "---":
            return None
        end = next(i for i, line in enumerate(lines[1:], 1) if line.rstrip() == "---")
        text = "\n".join(lines[1:end])
        value = yaml.load(text, Loader=_loader(text))  # noqa: S506 - both loaders are safe ones
    except Exception as error:  # noqa: BLE001 - explicit YAML tags raise any type
        raise _Rejected("invalid_front_matter") from error
    return {} if value is None else value


def _terms(value, reason: str) -> list[str]:
    _require(isinstance(value, list) and len(value) <= 32, reason)
    _require(all(isinstance(item, str) and len(item) <= 100 for item in value), reason)
    terms = [" ".join(coding_taxonomy._words(item)) for item in value]
    # A bare "go" is an English verb; the shared vocabulary leaves it out for the same reason.
    _require(all(terms) and "go" not in terms, reason)
    return terms


def _by_language(value, reason: str) -> list[str]:
    _require(isinstance(value, dict) and set(value) <= {"it", "en"}, reason)
    return [term for language in sorted(value) for term in _terms(value[language], reason)]


def _contract(raw: bytes, parts: list[str]) -> tuple[list[str], list[str]]:
    """(aliases, exclude) of the folder ``parts``."""
    front = _front(raw)
    front = {} if front is None else front
    reason = "invalid_contract"
    _require(isinstance(front, dict) and set(front) <= _CONTRACT_FIELDS, reason)
    scope = front.get("scope", "")
    _require(isinstance(scope, str) and len(scope) <= 200, reason)
    if "concept" in front:  # only the technology and activity folders name a concept
        facet = {2: "technology", 3: "activity"}.get(len(parts))
        _require(facet and front["concept"] == _concept(facet, parts[-1]), reason)
    return (
        _by_language(front.get("aliases", {}), reason),
        _terms(front.get("exclude", []), reason),
    )


def _concept(facet: str, label: str) -> str | None:
    return coding_taxonomy._FACETS[facet].get(tuple(coding_taxonomy._words(label)))


def _placement(path: str) -> tuple[str | None, str | None, str]:
    """(technology, activity, kind) stated by the logical path of a card."""
    parts = path.split("/")
    _require(len(parts) == 5 and parts[3] in KINDS, "invalid_path")
    for part in parts:
        _require(part.split(".", 1)[0].casefold() not in _RESERVED, "reserved_name")
    name, _, kind = parts[4].removesuffix(".md").rpartition(".")
    _require(all(map(_SEGMENT.fullmatch, [*parts[:4], name])), "invalid_name")
    _require(kind == KINDS[parts[3]], "kind_mismatch")
    technology = None if parts[1] == GENERAL else _concept("technology", parts[1])
    _require(technology or parts[1] == GENERAL, "unknown_technology")
    activity = None if parts[2] == GENERAL else _concept("activity", parts[2])
    _require(activity or parts[2] == GENERAL, "unknown_activity")
    return technology, activity, kind


def _card_front(raw: bytes) -> dict:
    front = _front(raw)
    _require(front is not None, "invalid_front_matter")
    reason = "invalid_card"
    _require(isinstance(front, dict) and _CARD_REQUIRED <= set(front) <= _CARD_FIELDS, reason)
    _require(type(front["schema"]) is int and front["schema"] == 1, reason)
    _require(front["mode"] == "reference", reason)
    _require(isinstance(front["id"], str) and _CARD_ID.fullmatch(front["id"]), reason)
    source = front["source"]
    _require(isinstance(source, dict) and set(source) == {"origin", "kind", "name"}, reason)
    _require(all(isinstance(value, str) for value in source.values()), reason)
    _require(_ORIGIN.fullmatch(source["origin"]) and _NAME.fullmatch(source["name"]), reason)
    _require(source["kind"] in KINDS.values(), reason)
    related = front.get("related", [])
    _require(isinstance(related, list) and all(isinstance(r, str) for r in related), reason)
    _require(isinstance(front.get("proposed", False), bool), reason)
    return front


def _card(path: str, raw: bytes, front: dict, contracts: dict) -> Card:
    technology, activity, kind = _placement(path)
    source = front["source"]
    _require(source["kind"] == kind, "kind_mismatch")
    own = _by_language(front["aliases"], "invalid_card")
    excluded = _terms(front.get("exclude", []), "invalid_card")
    _require(not front.get("proposed"), "proposed")
    parts, revision = path.split("/")[:-1], hashlib.sha256(raw)
    inherited: set[str] = set()
    folder_excluded: set[str] = set()
    for depth in range(len(parts) + 1):  # root first: the more specific folder restricts
        entry = contracts.get("/".join(parts[:depth]))
        if entry is None:
            continue
        contract_raw, terms = entry
        _require(terms is not None, "invalid_contract")
        revision.update(contract_raw)
        inherited = (inherited - set(terms[1])) | set(terms[0])
        folder_excluded |= set(terms[1])
    placed = (("technology", technology), ("activity", activity))
    facts = [("kind", kind, "own")]
    facts += [(dimension, concept, "inherited") for dimension, concept in placed if concept]
    facts += [("alias", term, "own") for term in set(own)]
    facts += [("alias", term, "inherited") for term in inherited - set(excluded) - set(own)]
    facts += [("exclude", term, "own") for term in set(excluded)]
    facts += [("exclude", term, "inherited") for term in folder_excluded]
    return Card(
        front["id"],
        _identity(source["origin"], kind, source["name"]),
        path,
        tuple(sorted(facts)),
        revision.hexdigest()[:16],
        tuple(front.get("related", [])),
    )


def _walk(root: Path, diagnostics: list) -> list[tuple[str, Path]]:
    """(logical path, file) of every Markdown file; links are reported and never followed."""
    found = []
    for folder, folders, files in os.walk(root):
        base = Path(folder)
        for name in sorted([*folders, *files]):
            entry = base / name
            path = unicodedata.normalize("NFC", entry.relative_to(root).as_posix())
            if entry.resolve() != base.resolve() / name:  # symlink or Windows junction
                diagnostics.append({"path": path, "reason": "link"})
                if name in folders:
                    folders.remove(name)
            elif name.lower().endswith(".md") and entry.is_file():
                found.append((path, entry))
        _require(len(found) <= MAX_FILES, "too_many_files")
        folders.sort()
    return sorted(found)


def _related_problems(cards: list[Card]) -> dict[str, str]:
    graph = {card.card_id: card.related for card in cards}

    def reaches_itself(start: str) -> bool:
        seen, pending = set(), list(graph[start])
        while pending:
            current = pending.pop()
            if current == start:
                return True
            if current not in seen:
                seen.add(current)
                pending += graph.get(current, ())
        return False

    return {card_id: "related_cycle" for card_id in graph if reaches_itself(card_id)}


def _read_files(files, digest, reject) -> tuple[dict, list]:
    """(folder contracts, card front matters) of the files that pass their own checks."""
    folded = [path.casefold() for path, _ in files]
    contracts, fronts = {}, []
    for path, file in files:
        with file.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        digest.update(f"{path}|{hashlib.sha256(raw).hexdigest()}\n".encode())
        folder, _, name = path.rpartition("/")
        try:
            _require(folded.count(path.casefold()) == 1, "case_collision")
            _require(len(raw) <= MAX_BYTES, "file_too_large")
            if name == CONTRACT:
                parts = folder.split("/") if folder else []
                contracts[folder] = (raw, _contract(raw, parts))
            else:
                fronts.append((path, raw, _card_front(raw)))
        except _Rejected as error:
            reject(path, error)
            if name == CONTRACT:  # its restrictions are unknown: nothing below is trusted
                contracts[folder] = (raw, None)
    return contracts, fronts


def _build_cards(fronts, contracts, reject) -> tuple[list[Card], list]:
    """(sound cards, (path, identity) of every readable card)."""
    ids = [front["id"] for _, _, front in fronts]
    cards, references = [], []
    for path, raw, front in fronts:
        source = front["source"]
        references.append((path, _identity(source["origin"], source["kind"], source["name"])))
        try:
            _require(ids.count(front["id"]) == 1, "duplicate_id")
            cards.append(_card(path, raw, front, contracts))
        except _Rejected as error:
            reject(path, error)
    return cards, references


def _without_cycles(cards, known: set, reject) -> list[Card]:
    """Drop the cards on a ``related`` cycle; an unknown relation is only reported."""
    problems = _related_problems(cards)
    for card in cards:
        if card.card_id in problems:
            reject(card.path, problems[card.card_id])
        elif set(card.related) - known:
            reject(card.path, "unknown_related")  # reported, the card itself is sound
    return [card for card in cards if card.card_id not in problems]


def load(root: Path) -> Catalog:
    """Read and validate a catalog, without looking at what is installed."""
    if not root.is_dir():
        return Catalog("absent", diagnostics=({"path": str(root), "reason": "no_catalog"},))
    root = root.resolve()
    diagnostics: list[dict] = []

    def reject(path: str, reason) -> None:
        diagnostics.append({"path": path, "reason": str(reason)})

    digest = hashlib.sha256(
        f"directory-catalog:{SCHEMA_VERSION}:{coding_taxonomy.VOCABULARY_DIGEST}\n".encode()
    )
    try:
        contracts, fronts = _read_files(_walk(root, diagnostics), digest, reject)
    except (OSError, _Rejected) as error:
        reason = str(error) if isinstance(error, _Rejected) else "unreadable"
        return Catalog("invalid", diagnostics=({"path": str(root), "reason": reason},))
    cards, references = _build_cards(fronts, contracts, reject)
    sound = _without_cycles(cards, {front["id"] for _, _, front in fronts}, reject)
    return Catalog(
        "ok", tuple(sound), tuple(diagnostics), digest.hexdigest(), tuple(references)
    )


# --- compilation --------------------------------------------------------------------------


def resolve(catalog: Catalog, staged: dict[str, dict]) -> Catalog:
    """Keep the cards that name exactly one staged source, once, and give them its staging key."""
    keys: dict[str, list[str]] = {}
    for key, entry in staged.items():
        keys.setdefault(_identity(entry["origin"], entry["kind"], entry["name"]), []).append(key)
    cards, diagnostics, seen = [], list(catalog.diagnostics), set()
    for card in catalog.cards:
        matches = keys.get(card.identity, [])
        if len(matches) != 1:
            reason = "ambiguous_source" if matches else "missing_source"
        elif card.identity in seen:
            reason = "duplicate_source"
        else:
            seen.add(card.identity)
            cards.append(replace(card, name=matches[0]))
            continue
        diagnostics.append({"path": card.path, "reason": reason})
    return replace(catalog, cards=tuple(cards), diagnostics=tuple(diagnostics))


def write_table(db: Connection, cards) -> int:
    """Create and fill the table; with no card the database is left as it was."""
    rows = [
        (card.card_id, card.name, card.path, *fact, card.revision)
        for card in cards
        for fact in card.facts
    ]
    if not rows:
        return 0
    db.execute("""
        CREATE TABLE fsr_directory_facets (
            card_id TEXT NOT NULL, name TEXT NOT NULL, path TEXT NOT NULL,
            dimension TEXT NOT NULL, concept TEXT NOT NULL, provenance TEXT NOT NULL,
            revision TEXT NOT NULL, PRIMARY KEY (card_id, dimension, concept, provenance)
        ) WITHOUT ROWID
        """)
    for index, columns in (
        ("concept", "dimension, concept"), ("card", "card_id"), ("name", "name, dimension")
    ):
        db.execute(f"CREATE INDEX fsr_directory_by_{index} ON fsr_directory_facets ({columns})")
    with db:
        db.executemany("INSERT INTO fsr_directory_facets VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    return len(rows)


def _report(catalog: Catalog, **extra) -> dict:
    report = {
        "status": catalog.status,
        "cards": len(catalog.cards),
        **extra,
        "diagnostics": list(catalog.diagnostics[:20]),
        "diagnostic_count": len(catalog.diagnostics),
    }
    if catalog.note:
        report["note"] = catalog.note
    return report


def compile_index(db: Connection, catalog: Catalog, staged: dict[str, dict]) -> dict:
    """Add ``fsr_directory_facets`` to a staged registry and return the summary entry."""
    published = {
        name for (name,) in db.execute("SELECT name FROM capabilities WHERE status='enabled'")
    }
    resolved = resolve(catalog, {k: v for k, v in staged.items() if k in published})
    return _report(resolved, rows=write_table(db, resolved.cards))


# --- variants for the laboratory (no CLI) ---------------------------------------------------


def _from_folders(fact: tuple[str, str, str]) -> bool:
    return fact[2] == "inherited"


def _flat(card: Card) -> Card:
    return replace(card, facts=tuple(sorted(
        (dimension, concept, "own")
        for dimension, concept, provenance in card.facts
        if provenance == "own" or dimension in ("technology", "activity")
    )))


def _donors(cards, seed: int) -> dict[str, Card]:
    """Card id -> another card of the same kind, drawn with ``seed``."""
    generator, donors = random.Random(seed), {}
    for kind in KINDS.values():
        group = sorted(
            (c for c in cards if c.identity.split("|")[1] == kind), key=lambda c: c.card_id
        )
        generator.shuffle(group)
        donors.update((card.card_id, group[i - 1]) for i, card in enumerate(group))
    return donors


def _transplant(card: Card, donor: Card) -> Card:
    """``card`` with the path and the inherited context of ``donor``; its own aliases win."""
    own = [fact for fact in card.facts if not _from_folders(fact)]
    aliases = {fact[1] for fact in own if fact[0] == "alias"}
    placed = [
        fact for fact in donor.facts
        if _from_folders(fact) and not (fact[0] == "alias" and fact[1] in aliases)
    ]
    return replace(card, path=donor.path, facts=tuple(sorted(own + placed)))


def lab_variant(cards, variant: str, seed: int = 0) -> tuple[Card, ...]:
    """D1: the same concepts and card aliases, flat, without inherited context.
    D4: every card takes the path and inherited context of another card of its kind."""
    cards = tuple(cards)
    if variant == "D1":
        return tuple(map(_flat, cards))
    if variant != "D4":
        raise ValueError(f"unknown variant: {variant}")
    donors = _donors(cards, seed)
    return tuple(_transplant(card, donors[card.card_id]) for card in cards)


# --- management ---------------------------------------------------------------------------


def _definition(source) -> bytes:
    file = source.path / "SKILL.md" if source.kind == "skill" else source.path
    try:
        return file.read_bytes()
    except OSError:
        return b""


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "resource"
    return f"{slug}-resource" if slug in _RESERVED else slug


def _classify(source) -> tuple[str, str | None] | None:
    """(technology, activity) from the name and the lead of the description; None when unsure."""
    title = source.display.split(":", 1)[-1]
    try:
        front = _front(_definition(source))
    except _Rejected:
        front = None
    description = str(front.get("description", "")) if isinstance(front, dict) else ""
    lead = coding_taxonomy._SCOPE_END.split(description.strip()[:400], maxsplit=1)[0]
    facets = coding_taxonomy._FACETS
    technology = coding_taxonomy._concepts(title, facets["technology"])
    activity = coding_taxonomy._concepts(title, facets["activity"])
    activity = activity or coding_taxonomy._concepts(lead, facets["activity"])
    # "go-build" names the language; the word alone, in prose, stays an English verb.
    if not technology and coding_taxonomy._words(title)[:1] == ["go"] and activity:
        technology = {"go"}
    if len(technology) != 1 or len(activity) > 1:
        return None
    return technology.pop(), next(iter(activity), None)


def _card_folder(technology: str, activity: str | None, kind: str) -> str:
    return "/".join((
        "data" if technology in DATABASES else "software",
        "golang" if technology == "go" else _slug(technology),
        activity or GENERAL,
        f"{kind}s",
    ))


def _free_path(folder: str, title: str, origin: str, kind: str, taken: set, root: Path):
    """(name, path) of a new card that overwrites neither a proposal nor a file."""
    name, number = _slug(title), 1
    while (path := f"{folder}/{name}.{kind}.md") in taken or (root / path).exists():
        number += 1
        name = f"{_slug(title)}-{origin}" + (f"-{number}" if number > 2 else "")
    return name, path


def _proposed_card(source, origin: str, name: str, title: str) -> dict:
    words = " ".join(coding_taxonomy._words(title))
    return {
        "schema": 1,
        "id": f"{origin}.{source.kind}.{name}",
        "mode": "reference",
        "proposed": True,
        "source": {"origin": source.origin, "kind": source.kind, "name": source.display},
        "aliases": {"it": [], "en": [words] if words not in ("", "go") else []},
    }


def inventory(sources, root: Path) -> dict:
    """Proposed cards for the sources no card refers to; a name no card can state is only queued.
    A resource without a sure technology and activity is proposed under general/general."""
    known = {identity for _, identity in load(root).references}
    proposals, queue, taken = [], [], set()
    for source in sorted(sources, key=lambda s: (s.kind, s.display, s.origin)):
        identity = _identity(source.origin, source.kind, source.display)
        if identity in known:
            continue
        known.add(identity)
        if not _NAME.fullmatch(source.display):
            queue.append({"origin": source.origin, "kind": source.kind, "name": source.display})
            continue
        title = source.display.split(":", 1)[-1]
        origin = _slug(source.origin.removeprefix("plugin:"))
        folder = _card_folder(*(_classify(source) or (GENERAL, None)), source.kind)
        name, path = _free_path(folder, title, origin, source.kind, taken, root)
        taken.add(path)
        proposals.append({"path": path, "card": _proposed_card(source, origin, name, title)})
    return {"proposals": proposals, "queue": queue}


def _renames(added: list, removed: list, previous: dict, now: dict) -> list[list[str]]:
    """Move out of ``added`` and ``removed`` the pairs with the same definition, origin and kind."""
    renamed = []
    for old in list(removed):
        same_group = old.rsplit("|", 1)[0]
        for new in added:
            if now[new] == previous[old] and new.rsplit("|", 1)[0] == same_group:
                renamed.append([old, new])
                removed.remove(old)
                added.remove(new)
                break
    return renamed


def _write_cards(root: Path, proposals: list[dict]) -> list[str]:
    """Create the proposed card files, never over an existing one; return their paths."""
    written = []
    for item in proposals:
        target = root / item["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        _require(target.parent.resolve().is_relative_to(root.resolve()), "link")
        front = yaml.safe_dump(item["card"], sort_keys=False, allow_unicode=True)
        with target.open("x", encoding="utf-8") as stream:
            stream.write(f"---\n{front}---\n")
        written.append(item["path"])
    return written


def sync(sources, root: Path, write: bool = False) -> dict:
    """Compare what is installed with the last written state. With ``write`` add the proposed cards
    and the state file; existing files are never changed."""
    try:
        previous = json.loads((root / LOCK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    now = {
        _identity(s.origin, s.kind, s.display): hashlib.sha256(_definition(s)).hexdigest()
        for s in sources
    }
    added, removed = sorted(set(now) - set(previous)), sorted(set(previous) - set(now))
    renamed = _renames(added, removed, previous, now)
    found = inventory(sources, root)
    report = {
        "status": "ok",
        "added": added,
        "removed": removed,
        "changed": sorted(k for k in set(now) & set(previous) if now[k] != previous[k]),
        "renamed": renamed,
        "orphans": sorted(path for path, identity in load(root).references if identity not in now),
        "new_cards": [item["path"] for item in found["proposals"]],
        "queue": found["queue"],
        "written": [],
    }
    if write:
        report["written"] = _write_cards(root, found["proposals"])
        root.mkdir(parents=True, exist_ok=True)
        (root / LOCK).write_text(json.dumps(now, sort_keys=True, indent=1), encoding="utf-8")
    return report


def validate(sources, root: Path) -> dict:
    """What ``init-index`` would compile from ``root`` for these sources."""
    staged = {
        str(number): {"origin": s.origin, "kind": s.kind, "name": s.display}
        for number, s in enumerate(sources)
    }
    return _report(resolve(load(root), staged))
