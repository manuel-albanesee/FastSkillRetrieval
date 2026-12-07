"""Run one real Claude Code prompt and print the FSR delivery recorded for that session."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from fastskillretrieval.install_agent import ASSETS, CLAUDE_HOOK_ASSETS, MARKER

DEFAULT_PROMPT = "Verifica che lo schema Prisma sia scritto bene"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path, help="Project catalog to index")
    parser.add_argument("--state", required=True, type=Path, help="Parent of the pilot data folder")
    parser.add_argument("--mode", required=True, choices=("shadow", "apply"))
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    args = parser.parse_args()
    project = args.project.resolve()
    if not project.is_dir():
        parser.error(f"Catalog project does not exist: {project}")
    claude = shutil.which("claude")
    if not claude or not shutil.which("node"):
        parser.error("Claude Code and Node must be available on PATH")

    state = args.state.resolve() / "fsr-fallback"
    env = {**os.environ, "FSR_HOME": str(state), "FSR_LEARNING_MODE": "collect",
           "FSR_CODING_TAXONOMY": "1", "FSR_CODING_FALLBACK": args.mode,
           "FSR_MODE": "inject", "FSR_INTENT_MODE": "enforce", "FSR_DISTILLED_INDEX": "0"}
    subprocess.run([sys.executable, "-m", "fastskillretrieval", "init-index", "--agent", "claude",
                    "--project", str(project), "--if-stale"], env=env, check=True)

    sid = str(uuid.uuid4())
    with tempfile.TemporaryDirectory(prefix="fsr-pilot-") as folder:
        work = Path(folder)
        hooks = work / "hooks"
        hooks.mkdir()
        for asset in (MARKER, *CLAUDE_HOOK_ASSETS):
            shutil.copyfile(ASSETS / asset, hooks / asset)
        settings = work / ".claude" / "settings.local.json"
        settings.parent.mkdir()
        hook = {"type": "command", "command": "node ./hooks/fsr-hook.cjs claude", "timeout": 5}
        settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [hook]}]}}),
                            encoding="utf-8")
        # No tool calls are needed to measure what UserPromptSubmit delivered.
        subprocess.run([claude, "-p", "--setting-sources", "local", "--session-id", sid,
                        "--tools", "", "--strict-mcp-config"], cwd=work, env=env,
                       input=args.prompt, encoding="utf-8", check=True)

    db_path = state / "learning" / "reviews.sqlite3"
    if not db_path.is_file():
        raise SystemExit(f"Missing FSR hook receipt for session {sid}")
    with sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True) as db:
        rows = db.execute("SELECT dossier FROM cases WHERE session=?", (sid,)).fetchall()
    if len(rows) != 1:
        raise SystemExit(f"Expected one FSR receipt for {sid}, found {len(rows)}")
    dossier = json.loads(rows[0][0])
    if (dossier.get("prompt") != args.prompt or "coding_taxonomy" not in dossier
            or dossier.get("index_profile") != "base"):
        raise SystemExit(f"Unexpected prompt, index or hook in receipt for {sid}")
    result = {"session": sid, "mode": args.mode, "index": dossier["index_version"],
              "route": dossier["retrieval_route"], "shown_candidates": dossier["shown_candidates"],
              "delivery": dossier["delivery"], "coding_taxonomy": dossier["coding_taxonomy"]}
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
