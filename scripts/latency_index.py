"""Build the synthetic index of the CI latency measure: deterministic, with no external data.

Usage: python scripts/latency_index.py --out DIR [--size 590]
DIR/fsr-home is the FSR_HOME to give latency_bench.cjs; DIR/user holds the generated resources.
"""

import argparse
import sys
from pathlib import Path

from fastskillretrieval.agent_index import init_index

SIZE = 590
TECHNOLOGIES = ("python", "golang", "typescript", "react", "kotlin", "java", "spring boot",
                "rust", "django", "docker", "kubernetes", "postgresql", "gradle", "swift", "php")
ACTIVITIES = ("review", "build", "test", "debug", "refactor", "deploy", "document", "optimise")
SUBJECTS = ("dependency injection", "database migrations", "api endpoints", "memory leaks",
            "ci pipeline", "unit coverage", "security findings", "slow queries",
            "compile errors", "coroutine flows", "ingress manifests", "release notes")


def resource(index: int) -> tuple[str, str, str]:
    """Kind, unique name and description; two resources in three are skills."""
    technology = TECHNOLOGIES[index % len(TECHNOLOGIES)]
    activity = ACTIVITIES[(index // len(TECHNOLOGIES)) % len(ACTIVITIES)]
    subject = SUBJECTS[(index * 7 + index // 120) % len(SUBJECTS)]
    kind = ("skill", "skill", "skill", "skill", "agent", "command")[index % 6]
    name = f"{technology.replace(' ', '-')}-{activity}-{index:04d}"
    return kind, name, f"{activity} {technology} {subject} in an existing project"


def generate(user: Path, size: int) -> None:
    for index in range(size):
        kind, name, text = resource(index)
        folder = user / ".claude" / f"{kind}s"
        file = folder / name / "SKILL.md" if kind == "skill" else folder / f"{name}.md"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(
            f"---\nname: {name}\ndescription: {text}\n---\n\n# {name}\n\n"
            f"Use this to {text}.\n" + f"Step: {text}, then verify the result.\n" * 20,
            encoding="utf-8", newline="\n",
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--size", type=int, default=SIZE)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if args.size < 1 or (out.exists() and any(out.iterdir())):
        print("--size must be positive and --out new or empty")
        return 2
    user = out / "user"
    generate(user, args.size)
    summary = init_index("claude", home=user, env={"FSR_HOME": str(out / "fsr-home")})
    print(f"indexed {summary['published']} of {args.size} resources in {summary['seconds']}s")
    return 0 if summary["published"] == args.size else 1


if __name__ == "__main__":
    sys.exit(main())
