import argparse
import json
from pathlib import Path

from fastskillretrieval.agent_index import init_index

parser = argparse.ArgumentParser()
parser.add_argument("--extended", action="store_true")
args = parser.parse_args()
root = Path.cwd()
baseline = root / ".icm/retrieval-it/00_baseline"
host = baseline / ("host-extended" if args.extended else "host")
fsr = baseline / ("fsr-extended" if args.extended else "fsr")
plugins = {"ecc": "ECC"}
if args.extended:
    plugins.update({"vercel": "vercel-plugin", "cloudflare": "cloudflare-skills"})
installed = host / ".claude/plugins/installed_plugins.json"
installed.parent.mkdir(parents=True, exist_ok=True)
installed.write_text(json.dumps({"plugins": {
    f"{name}@fixture": [{"installPath": str(root / ".work" / repo)}]
    for name, repo in plugins.items()
}}))
summary = init_index("claude", home=host, project=root / ".work/Caronte",
                     env={"FSR_HOME": str(fsr)}, log=print)
output = baseline / ("index-extended.json" if args.extended else "index-build.json")
output.write_text(json.dumps(summary, indent=2) + "\n")
print(summary)
