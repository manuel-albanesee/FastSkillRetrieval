import json
from pathlib import Path
import shutil

from fastskillretrieval import agent_review
from fastskillretrieval.agent_index import init_index

root = Path.cwd()
run = root / ".icm/retrieval-it"
screen = run / "01_screen"
base = run / "00_baseline"
fsr = screen / "reviewed"
shutil.copytree(base / "fsr/sources", fsr / "sources", dirs_exist_ok=True)
env = {"FSR_HOME": str(fsr)}
for agent, (label, description, keywords) in json.loads((screen / "review-input.json").read_text()).items():
    result = agent_review.apply("claude", f"agent--{agent}", description, label, 4, 4,
                                env=env, keywords=keywords)
    assert result["status"] == "ok", result
result = init_index("claude", home=base / "host", project=root / ".work/Caronte", env=env)
assert result["published"] == 518 and result["skipped_count"] == 0, result
assert agent_review.summary("claude", env)["reviewed"] == 7
print(result)
