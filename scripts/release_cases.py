"""Convert the historical TSV replays to a v2 case set and validate v2 case sets.

Usage: release_cases.py convert [--data DIR] [--out FILE]
       release_cases.py validate FILE [FILE ...]
Exit codes: 0 valid, 1 rejected.
"""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).parents[1]
FILES = (
    "retrieval-combinations/02_confirm/cases",
    "selection-agreement/confirmation",
    "selection-agreement/compound",
    "technology-agreement/cases",
    "technology-agreement/taxonomy",
)
KINDS = (r"\b(commands?|comand[oi])\b", r"\b(subagents?|agents?|agent[ei]|subagenti)\b",
         r"\bskills?\b")


def request_type(groups: list) -> str:
    return ("negative", "single", "compound")[min(len(groups), 2)]


def segment(prompt: str) -> str:
    named = sum(bool(re.search(pattern, prompt, re.IGNORECASE)) for pattern in KINDS)
    return "typed" if named == 1 else "unclassified"


def convert(data: Path) -> dict:
    cases = []
    for name in FILES:
        lines = (data / f"{name}.tsv").read_text(encoding="utf-8").strip().splitlines()
        for number, line in enumerate(lines, 1):
            columns = line.split("|")
            lang, target, prompt = columns[0], columns[-2], columns[-1]
            groups = [group.split(",") for group in target.split(";")] if target else []
            ident = f"{name}:{number}"
            cases.append({
                "id": ident, "family": f"legacy:{ident}", "lang": lang, "origin": "synthetic",
                "split": "dev", "prompt": prompt, "request": request_type(groups),
                "groups": groups, "allow_shared": False, "exclusions": [],
                "segment": segment(prompt),
                "rationale": "Historical replay label, not reviewed for v2.",
                "criterion": "Every group has its own visible resource."
                if groups else "No resource name is visible.",
            })
    meta = {"id": "legacy-151", "split": "dev", "consulted": True, "client": "claude",
            "catalog": "fsr-extended"}
    return {"version": 2, "kind": "cases", "set": meta, "cases": cases}


def normalized(prompt: str) -> str:
    return " ".join(unicodedata.normalize("NFC", prompt).lower().split())


def id_list(value) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(item, str) and item for item in value)


def case_problems(case: dict, split: str) -> list[str]:
    name = case["id"]
    found = []
    if case["lang"] not in ("en", "it"):
        found.append(f"{name}: unknown lang")
    if case["split"] != split:
        found.append(f"{name}: case split differs from the set split")
    groups = case["groups"]
    if not all(map(id_list, groups)) or case["request"] != request_type(groups):
        found.append(f"{name}: groups do not match the request type")
    elif {item for group in groups for item in group} & set(case["exclusions"]):
        found.append(f"{name}: an expected resource is also excluded")
    return found


def register_case(case: dict, problems: list, ids: set, prompts: set, families: dict) -> None:
    """Report a repeated id or prompt and remember in which partitions the family appears."""
    if case["id"] in ids:
        problems.append(f"{case['id']}: duplicate id")
    ids.add(case["id"])
    prompt = normalized(case["prompt"])
    if prompt in prompts:
        problems.append(f"{case['id']}: duplicate prompt")
    prompts.add(prompt)
    families.setdefault(case["family"], set()).add(case["split"])


def check_set(document: dict, problems: list, ids: set, prompts: set, families: dict) -> None:
    if document["version"] != 2 or document["kind"] != "cases":
        problems.append("not a version 2 case set")
        return
    meta = document["set"]
    if meta["split"] == "blind" and meta["consulted"] is not False:
        problems.append(f"{meta['id']}: blind set already consulted")
    for case in document["cases"]:
        problems += case_problems(case, meta["split"])
        register_case(case, problems, ids, prompts, families)


def validate(documents: list[dict]) -> list[str]:
    """AC-06 and group coherence over one or more case sets, taken together."""
    problems: list[str] = []
    ids: set = set()
    prompts: set = set()
    families: dict = {}
    for document in documents:
        try:
            check_set(document, problems, ids, prompts, families)
        except (KeyError, TypeError, AttributeError):
            problems.append("malformed case set")
    problems += [f"{family}: family in several partitions"
                 for family, splits in families.items() if len(splits) > 1]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("convert")
    build.add_argument("--data", type=Path, default=ROOT / "docs" / "experiments" / "data")
    build.add_argument("--out", type=Path, default=ROOT / "evaluations" / "release-v2" / "dev.json")
    check = commands.add_parser("validate")
    check.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args(argv)
    if args.command == "convert":
        document = convert(args.data)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(document, ensure_ascii=False, indent=1) + "\n"
        args.out.write_text(text, encoding="utf-8", newline="\n")
        documents = [document]
    else:
        documents = [json.loads(path.read_text(encoding="utf-8")) for path in args.files]
    problems = validate(documents)
    for problem in problems:
        print(problem)
    total = sum(len(document.get("cases", [])) for document in documents)
    print(f"{total} cases, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
