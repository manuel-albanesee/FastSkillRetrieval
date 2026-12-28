"""Check that wheel and sdist ship every runtime asset and that the wheel installs cleanly."""

import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path("src/fastskillretrieval/assets")
EXCLUDED = {"listing.jsonl", "config.json"}
FOREIGN = "echo foreign-hook-must-survive"


def expected_assets(root: Path) -> set[str]:
    base = root / ASSETS
    return {
        path.relative_to(base).as_posix()
        for path in base.rglob("*")
        if path.is_file()
        and path.name not in EXCLUDED
        and not path.name.endswith(".test.ts")
        and "__pycache__" not in path.parts
    }


def archive_names(path: Path) -> list[str]:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            return archive.namelist()
    with tarfile.open(path) as archive:
        return archive.getnames()


def missing_assets(path: Path, expected: set[str]) -> list[str]:
    marker = "fastskillretrieval/assets/"
    shipped = {name.split(marker, 1)[1] for name in archive_names(path) if marker in name}
    return sorted(expected - shipped)


def single(dist: Path, pattern: str) -> Path:
    found = list(dist.glob(pattern))
    if len(found) != 1:
        raise SystemExit(f"expected exactly one {pattern} in {dist}, found {len(found)}")
    return found[0]


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"install check failed: {message}")


def commands_in(settings: Path) -> list[str]:
    hooks = json.loads(settings.read_text(encoding="utf-8")).get("hooks", {})
    return [
        hook["command"]
        for entries in hooks.values()
        for entry in entries
        for hook in entry.get("hooks", [])
    ]


def smoke_install(wheel: Path, root: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="fsr-package-") as temporary:
        work = Path(temporary).resolve()
        check(not work.is_relative_to(root.resolve()), "temporary directory is inside the project")
        environment = work / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        scripts = "Scripts" if os.name == "nt" else "bin"
        python = environment / scripts / ("python.exe" if os.name == "nt" else "python")
        home = work / "home"
        settings = home / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        foreign = {"hooks": [{"type": "command", "command": FOREIGN}]}
        settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [foreign]}}), "utf-8")
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
        env.update(HOME=str(home), USERPROFILE=str(home), FSR_HOME=str(work / "fsr"))

        def run(*args: str) -> str:
            process = subprocess.run(
                [str(python), "-I", *args], cwd=work, env=env, capture_output=True, text=True
            )
            check(process.returncode == 0, f"{args}: {process.stdout}{process.stderr}")
            return process.stdout

        run("-m", "pip", "install", "--quiet", str(wheel.resolve()))
        origin = run("-c", "import fastskillretrieval; print(fastskillretrieval.__file__)")
        check(
            Path(origin.strip()).resolve().is_relative_to(environment),
            f"package imported from {origin.strip()}",
        )
        fsr = ("-m", "fastskillretrieval")
        install = (*fsr, "install", "--agent", "claude", "--no-index")
        run(*install)
        first = commands_in(settings)
        run(*install)
        second = commands_in(settings)
        check(sorted(first) == sorted(second), "second install changed the hook list")
        check(FOREIGN in second, "foreign hook removed by install")
        check(any("fsr-hook.cjs" in command for command in second), "no FSR hook registered")
        run(*fsr, "uninstall", "--agent", "claude")
        check(commands_in(settings) == [FOREIGN], "uninstall did not restore the foreign hook only")
    print("install, reinstall and uninstall ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="Directory holding one wheel and one sdist")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--install", action="store_true", help="Also install the wheel in a venv")
    args = parser.parse_args(argv)
    expected = expected_assets(args.root)
    if not expected:
        print(f"no assets found under {args.root / ASSETS}")
        return 1
    wheel = single(args.dist, "*.whl")
    failed = False
    for label, path in (("wheel", wheel), ("sdist", single(args.dist, "*.tar.gz"))):
        for name in missing_assets(path, expected):
            failed = True
            print(f"{label}: missing {name}")
    if failed:
        return 1
    print(f"wheel and sdist contain all {len(expected)} assets")
    if args.install:
        smoke_install(wheel, args.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
