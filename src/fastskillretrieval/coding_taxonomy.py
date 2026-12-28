"""Index evidence for the optional coding-only retrieval scope."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from sqlite3 import Connection

_VOCABULARY_PATH = Path(__file__).with_name("assets") / "fsr-coding-vocabulary.json"
_VOCABULARY_BYTES = _VOCABULARY_PATH.read_bytes()
_VOCABULARY = json.loads(_VOCABULARY_BYTES)
VOCABULARY_DIGEST = hashlib.sha256(_VOCABULARY_BYTES).hexdigest()
# Part of the index signature: bump it when fsr_resource_types changes (--if-stale).
RESOURCE_TYPES_VERSION = 1
_TOKEN = re.compile(r"c\+\+|c#|\.net|[^\W_]+")
_SCOPE_END = re.compile(
    r"[.!?]\s|\n|\b(?:not|except|unlike|excluding|non supporta|tranne)\s", re.IGNORECASE
)


def _words(text: str) -> list[str]:
    return _TOKEN.findall(unicodedata.normalize("NFKC", text).lower())


def _aliases(facet: str) -> dict[tuple[str, ...], str]:
    return {
        tuple(_words(label)): concept
        for concept, alternatives in _VOCABULARY[facet].items()
        for label in (concept, *alternatives)
        if label != "go"  # An ordinary English verb unless expressed as Golang or Go language.
    }


_FACETS = {facet: _aliases(facet) for facet in ("technology", "activity")}


def _concepts(text: str, aliases: dict[tuple[str, ...], str]) -> set[str]:
    words = _words(text)
    longest = max(map(len, aliases))
    concepts = set()
    index = 0
    while index < len(words):
        for length in range(min(longest, len(words) - index), 0, -1):
            concept = aliases.get(tuple(words[index : index + length]))
            if concept is not None:
                concepts.add(concept)
                index += length
                break
        else:
            index += 1
    return concepts


def index_resource_types(db: Connection, sources: dict[str, dict]) -> None:
    """Store the operative type of each published resource (the registry calls them all skills).

    ``sources`` is the mapping written to sources.json, so the two cannot disagree."""
    with db:
        db.execute("""
            CREATE TABLE fsr_resource_types (
                name TEXT PRIMARY KEY, display TEXT NOT NULL,
                kind TEXT NOT NULL, origin TEXT NOT NULL
            ) WITHOUT ROWID
            """)
        names = db.execute("SELECT name FROM capabilities WHERE status='enabled'").fetchall()
        db.executemany(
            "INSERT INTO fsr_resource_types VALUES (?, ?, ?, ?)",
            (
                (name, entry["name"], entry["kind"], entry["origin"])
                for (name,) in names
                if (entry := sources.get(name))
            ),
        )


def index_facets(db: Connection, sources: dict[str, dict]) -> None:
    db.execute("CREATE TABLE fsr_coding_vocabulary (digest TEXT NOT NULL)")
    db.execute("INSERT INTO fsr_coding_vocabulary VALUES (?)", (VOCABULARY_DIGEST,))
    db.execute("""
        CREATE TABLE fsr_coding_facets (
            facet TEXT NOT NULL, concept TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
            evidence TEXT NOT NULL, PRIMARY KEY (facet, concept, name)
        ) WITHOUT ROWID
        """)
    db.execute("CREATE INDEX fsr_coding_by_resource ON fsr_coding_facets (name, facet)")
    for name, manifest_json in db.execute(
        "SELECT name, manifest FROM capabilities WHERE status='enabled'"
    ).fetchall():
        source = sources.get(name)
        if source is None:
            continue
        manifest = json.loads(manifest_json)
        title = source["name"].split(":", 1)[-1]
        description = manifest.get("description_original") or ""
        lead = _SCOPE_END.split(description.strip()[:400], maxsplit=1)[0]
        for facet, aliases in _FACETS.items():
            named = _concepts(title, aliases)
            described = _concepts(lead, aliases) - named
            if facet == "activity" and named:
                described.clear()  # A named role defines its primary activities.
            db.executemany(
                "INSERT INTO fsr_coding_facets VALUES (?, ?, ?, ?, ?)",
                (
                    (facet, concept, name, source["kind"], evidence)
                    for evidence, concepts in (("name", named), ("description", described))
                    for concept in sorted(concepts)
                ),
            )


def index_distilled_facets(db: Connection, name: str, kind: str, use_when: list[str]) -> None:
    """Fill missing dimensions with validated positive cues and preserve source evidence."""
    rows = db.execute("SELECT facet FROM fsr_coding_facets WHERE name=?", (name,))
    present = {facet for (facet,) in rows}
    for facet, aliases in _FACETS.items():
        if facet in present:
            continue
        concepts = set().union(*(_concepts(line, aliases) for line in use_when))
        db.executemany(
            "INSERT INTO fsr_coding_facets VALUES (?, ?, ?, ?, 'distilled')",
            ((facet, concept, name, kind) for concept in sorted(concepts)),
        )
