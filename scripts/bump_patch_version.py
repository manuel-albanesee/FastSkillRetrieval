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


def bump_patch() -> str:
    current = tomllib.loads(PROJECT.read_text(encoding="utf-8"))["project"]["version"]
    major, minor, patch = version_key(current)
    next_version = f"{major}.{minor}.{patch + 1}"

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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--push-range", nargs=2, metavar=("BEFORE", "AFTER"))
    args = parser.parse_args()
    if args.push_range:
        before, after = args.push_range
        if before != "0" * 40 and version_at(after) > version_at(before):
            print("This push already incremented the version.")
            return
    print(bump_patch())


if __name__ == "__main__":
    main()
