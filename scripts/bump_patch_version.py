"""Keep the package, Python API, and lockfile version in sync."""

import argparse
import re
import subprocess
import tomllib
from pathlib import Path

PROJECT = Path("pyproject.toml")
VERSION_FIELDS = {
    PROJECT: r'^name = "fastskillretrieval"\nversion = "(\d+\.\d+\.\d+)"$',
    Path("uv.lock"): r'^name = "fastskillretrieval"\nversion = "(\d+\.\d+\.\d+)"$',
    Path("src/fastskillretrieval/__init__.py"): r'^__version__ = "(\d+\.\d+\.\d+)"$',
}


def version_key(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split(".")))


def version_at(commit: str) -> tuple[int, ...]:
    data = subprocess.check_output(
        ["git", "show", f"{commit}:{PROJECT.as_posix()}"], text=True
    )
    return version_key(tomllib.loads(data)["project"]["version"])


def current_version() -> str:
    return tomllib.loads(PROJECT.read_text(encoding="utf-8"))["project"]["version"]


def write_version(current: str, next_version: str) -> str:
    """Replace ``current`` in the three files, or write none of them."""
    changes = {}
    for path, pattern in VERSION_FIELDS.items():
        content = path.read_text(encoding="utf-8")
        matches = list(re.finditer(pattern, content, re.MULTILINE))
        if len(matches) != 1 or matches[0].group(1) != current:
            raise SystemExit(f"Inconsistent FastSkillRetrieval version in {path}")
        start, end = matches[0].span(1)
        changes[path] = content[:start] + next_version + content[end:]

    for path, content in changes.items():
        path.write_text(content, encoding="utf-8", newline="\n")
    return next_version


def bump_patch() -> str:
    current = current_version()
    major, minor, patch = version_key(current)
    return write_version(current, f"{major}.{minor}.{patch + 1}")


def promote(version: str) -> str:
    """Explicit promotion chosen by the owner: a plain triplet, forwards only."""
    number = r"(0|[1-9][0-9]*)"
    if not re.fullmatch(rf"{number}\.{number}\.{number}", version):
        raise SystemExit(f"Not an X.Y.Z version: {version}")
    current = current_version()
    if version_key(version) <= version_key(current):
        raise SystemExit(f"{version} is not after the current version {current}")
    return write_version(current, version)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--push-range", nargs=2, metavar=("BEFORE", "AFTER"))
    mode.add_argument("--set", metavar="X.Y.Z", dest="target", help="Promote to this version")
    args = parser.parse_args(argv)
    if args.target is not None:
        print(promote(args.target))
        return
    if args.push_range:
        before, after = args.push_range
        if before != "0" * 40 and version_at(after) > version_at(before):
            print("This push already incremented the version.")
            return
    print(bump_patch())


if __name__ == "__main__":
    main()
